"""Image quality check (SPEC F1): blur, darkness, glare, resolution.

Measured on a copy scaled to 1000 px wide so thresholds do not depend on the
camera's resolution.
  * blur      = variance of the Laplacian (sharp edges give a high variance)
  * darkness  = mean grey level (0 black .. 255 white)
  * glare     = share of flat pixels much brighter than the paper (a lamp's reflection)
Issues with severity "fail" make the upload be refused with a clear message;
"warn" issues are shown but the document is still read.
"""

from dataclasses import asdict, dataclass

import cv2
import numpy as np

BLUR_FAIL, BLUR_WARN = 40.0, 90.0
DARK_FAIL, DARK_WARN = 50.0, 80.0
GLARE_WARN, GLARE_FAIL = 0.04, 0.15
MIN_SIDE = 500


@dataclass
class QualityIssue:
    code: str  # i18n key under "quality.<code>"
    severity: str  # "fail" | "warn"
    value: float


@dataclass
class QualityReport:
    ok: bool
    issues: list[QualityIssue]
    metrics: dict[str, float]

    def to_json(self) -> dict[str, object]:
        return {"ok": self.ok, "issues": [asdict(i) for i in self.issues], "metrics": self.metrics}


def decode_image(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("not a readable image")
    # Apply EXIF orientation if present (common in phone camera photos).
    try:
        from io import BytesIO  # noqa: PLC0415

        from PIL import Image, ImageOps  # noqa: PLC0415

        with Image.open(BytesIO(data)) as pil_img:
            exif = pil_img.getexif()
            if exif and exif.get(274, 1) != 1:
                transposed = ImageOps.exif_transpose(pil_img)
                if transposed is not None:
                    rgb = np.array(transposed.convert("RGB"))
                    return rgb[:, :, ::-1].copy()
    except (OSError, ValueError):
        return image
    return image


def check_quality(image: np.ndarray) -> QualityReport:
    height, width = image.shape[:2]
    scale = 1000 / width
    small = cv2.resize(image, (1000, max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    blur = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    brightness = float(grey.mean())
    # Glare: flat, almost white patches clearly BRIGHTER than the paper itself.
    # The paper's grey is the median of the bright (Otsu) part of the image, not of the
    # whole photo: in a phone photo the dark table around the page would otherwise pull
    # the median down and the plain paper would count as "glare" (found with the
    # real-document test, 2026-12-07). On paper that is already white (> 235) a
    # reflection cannot be told apart, so glare is not measured there.
    threshold, _ = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bright = grey[grey > threshold]
    paper = float(np.median(bright)) if bright.size > 0.2 * grey.size else float(np.median(grey))
    local_var = cv2.blur((grey.astype(np.float32) - cv2.blur(grey, (15, 15))) ** 2, (15, 15))
    glare = 0.0
    if paper <= 235:
        glare = float(((grey >= max(paper + 20, 245)) & (local_var < 4)).mean())
    metrics = {
        "blur": round(blur, 1),
        "brightness": round(brightness, 1),
        "glare": round(glare, 4),
        "paper": round(paper, 1),
        "width": float(width),
        "height": float(height),
    }

    issues: list[QualityIssue] = []
    if blur < BLUR_FAIL:
        issues.append(QualityIssue("too_blurry", "fail", blur))
    elif blur < BLUR_WARN:
        issues.append(QualityIssue("slightly_blurry", "warn", blur))
    if brightness < DARK_FAIL:
        issues.append(QualityIssue("too_dark", "fail", brightness))
    elif brightness < DARK_WARN:
        issues.append(QualityIssue("dark", "warn", brightness))
    if glare > GLARE_FAIL:
        issues.append(QualityIssue("glare", "fail", glare))
    elif glare > GLARE_WARN:
        issues.append(QualityIssue("glare", "warn", glare))
    if min(width, height) < MIN_SIDE:
        issues.append(QualityIssue("low_resolution", "fail", float(min(width, height))))
    return QualityReport(not any(i.severity == "fail" for i in issues), issues, metrics)
