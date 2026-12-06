"""Aadhaar Secure QR: offline decode + signature check (SPEC F5).

Format as we understand UIDAI's published "Secure QR Code" specification:
  QR text = a big decimal number -> integer -> bytes (big-endian)
  -> gzip-compressed payload. Inside the payload:
     [signed data][256-byte RSA signature (SHA-256, PKCS#1 v1.5)]
  signed data = text fields separated by byte 255, in this order (V2 starts with "V2"):
     email/mobile indicator, reference id, name, DOB (DD-MM-YYYY), gender (M/F/T),
     care of, district, landmark, house, location, pincode, post office, state,
     street, sub-district, VTC, (V2: last 4 digits of mobile), then the photo bytes.
  The reference id starts with the last 4 digits of the Aadhaar number.

TO VERIFY (with the UIDAI specification, not a scheme value): check this layout and the
signature scheme against UIDAI's official document and sample QR before using
real cards. We have only tested with QR codes WE generated and signed with our own
TEST key (backend/data/test_keys/). The real check needs UIDAI's public certificate,
configured with SECURE_QR_CERT_PATH; we do not download or ship it.

Privacy (SPEC F5): the decoded fields are used for the comparison only and are
never stored; callers keep just the result (verified yes/no, which fields match,
last 4 digits).
"""

import gzip
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.consistency.names import compare_names

SIGNATURE_BYTES = 256
SEPARATOR = 255
FIELDS = [
    "indicator",
    "reference_id",
    "name",
    "dob",
    "gender",
    "care_of",
    "district",
    "landmark",
    "house",
    "location",
    "pincode",
    "post_office",
    "state",
    "street",
    "sub_district",
    "vtc",
]


class QrError(Exception):
    pass


@dataclass
class QrData:
    """Decoded fields. Lives only in memory for the comparison."""

    version: str  # "V1" | "V2"
    name: str
    date_of_birth: str | None  # ISO
    gender: str | None  # female / male / transgender
    district: str
    aadhaar_last4: str
    signed: bytes
    signature: bytes


def read_qr_text(image: np.ndarray) -> str | None:
    """Find and decode a QR code in a BGR image (OpenCV). None if there is none.

    OpenCV's classic detector misses about 1 in 20 large, dense codes (measured on
    our test QRs); the Aruco-based detector is tried second, which decoded 30/30."""
    for detector in (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()):
        text, _, _ = detector.detectAndDecode(image)
        if text:
            return str(text)
    return None


def parse_payload(qr_text: str) -> QrData:
    if not qr_text.strip().isdigit():
        raise QrError("not_secure_qr")
    number = int(qr_text.strip())
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big")
    try:
        payload = gzip.decompress(raw)
    except (OSError, EOFError) as exc:
        raise QrError("not_secure_qr") from exc
    if len(payload) <= SIGNATURE_BYTES:
        raise QrError("too_short")
    signed, signature = payload[:-SIGNATURE_BYTES], payload[-SIGNATURE_BYTES:]
    parts = signed.split(bytes([SEPARATOR]))
    version = "V1"
    if parts and parts[0] == b"V2":
        version, parts = "V2", parts[1:]
    if len(parts) < len(FIELDS):
        raise QrError("bad_layout")
    text = {k: parts[i].decode("utf-8", errors="replace") for i, k in enumerate(FIELDS)}
    try:
        day, month, year = (int(x) for x in text["dob"].replace("/", "-").split("-"))
        dob: str | None = date(year, month, day).isoformat()
    except ValueError:
        dob = None
    gender = {"M": "male", "F": "female", "T": "transgender"}.get(text["gender"].strip().upper())
    last4 = text["reference_id"][:4]
    return QrData(
        version,
        text["name"],
        dob,
        gender,
        text["district"],
        last4 if last4.isdigit() else "",
        signed,
        signature,
    )


def load_public_key(path: str | Path) -> rsa.RSAPublicKey:
    """PEM public key or X.509 certificate (UIDAI publishes a certificate)."""
    data = Path(path).read_bytes()
    try:
        key = x509.load_pem_x509_certificate(data).public_key()
    except ValueError:
        key = serialization.load_pem_public_key(data)  # type: ignore[assignment]
    if not isinstance(key, rsa.RSAPublicKey):
        raise QrError("bad_key")
    return key


def verify_signature(data: QrData, key: rsa.RSAPublicKey) -> bool:
    try:
        key.verify(data.signature, data.signed, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        return False
    return True


@dataclass
class QrCheck:
    """What we keep: the result, never the decoded data."""

    found: bool
    verified: bool = False
    error: str | None = None
    matches: dict[str, bool] | None = None  # printed field -> same as in the QR?
    aadhaar_last4: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "found": self.found,
            "verified": self.verified,
            "error": self.error,
            "matches": self.matches,
            "aadhaar_last4": self.aadhaar_last4,
        }


def check_qr(image: np.ndarray, printed: dict[str, object], key_path: str | None) -> QrCheck:
    """Decode the QR on an Aadhaar image, verify it, compare with the printed fields."""
    text = read_qr_text(image)
    if text is None:
        return QrCheck(found=False)
    try:
        data = parse_payload(text)
    except QrError as exc:
        return QrCheck(found=True, error=str(exc))
    if not key_path or not Path(key_path).exists():
        return QrCheck(found=True, error="no_certificate", aadhaar_last4=data.aadhaar_last4)
    if not verify_signature(data, load_public_key(key_path)):
        return QrCheck(found=True, verified=False, error="bad_signature")
    matches: dict[str, bool] = {}
    if printed.get("name"):
        matches["name"] = compare_names(data.name, str(printed["name"])).verdict == "match"
    if printed.get("date_of_birth"):
        matches["date_of_birth"] = data.date_of_birth == printed["date_of_birth"]
    if printed.get("gender"):
        matches["gender"] = data.gender == printed["gender"]
    if printed.get("aadhaar_last4"):
        matches["aadhaar_last4"] = data.aadhaar_last4 == printed["aadhaar_last4"]
    return QrCheck(found=True, verified=True, matches=matches, aadhaar_last4=data.aadhaar_last4)


# ------------------------------------------------------------------ test QR (ours)


def build_test_payload(fields: dict[str, str], private_key: rsa.RSAPrivateKey) -> str:
    """Make a Secure-QR-shaped decimal string signed with OUR test key. For tests and
    the synthetic demo only: it is not a UIDAI QR and will not verify with UIDAI's
    certificate."""
    parts = [b"V2"] + [fields.get(k, "").encode("utf-8") for k in FIELDS] + [b"0000"]
    signed = bytes([SEPARATOR]).join(parts) + bytes([SEPARATOR])
    signature = private_key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    compressed = gzip.compress(signed + signature, mtime=0)
    return str(int.from_bytes(compressed, "big"))
