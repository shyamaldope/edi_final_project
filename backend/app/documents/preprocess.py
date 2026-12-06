"""Server-side clean-up before OCR (SPEC F1): crop to the document, deskew, denoise.

Each step is conservative: if it is not confident (no clear document outline, angle
too large to be a small tilt), it leaves the image unchanged.
"""

import cv2
import numpy as np


def crop_to_document(image: np.ndarray) -> tuple[np.ndarray, bool]:
    """If a large four-cornered outline is found (paper on a table), warp it flat."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(grey, (5, 5), 0), 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = image.shape[0] * image.shape[1]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if len(approx) != 4 or not 0.4 * area < cv2.contourArea(approx) < 0.98 * area:
            continue
        pts = approx.reshape(4, 2).astype(np.float32)
        s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
        ordered = np.array([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]])

        # Corners: 0 top-left, 1 top-right, 2 bottom-right, 3 bottom-left.
        sides = [
            float(np.linalg.norm(ordered[a] - ordered[b]))
            for a, b in [(0, 1), (3, 2), (0, 3), (1, 2)]
        ]
        w, h = int(max(sides[0], sides[1])), int(max(sides[2], sides[3]))
        target = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
        matrix = cv2.getPerspectiveTransform(ordered, target)
        return cv2.warpPerspective(image, matrix, (w, h)), True
    return image, False


def deskew(image: np.ndarray) -> tuple[np.ndarray, float]:
    """Rotate small tilts (0.3..15 degrees) of the text block back to horizontal."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    ink = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(ink > 0))
    if len(coords) < 100:
        return image, 0.0
    angle = float(cv2.minAreaRect(coords.astype(np.float32))[-1])
    angle = angle - 90 if angle > 45 else angle  # OpenCV reports 0..90
    if not 0.3 <= abs(angle) <= 15:
        return image, 0.0
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)
    rotated = cv2.warpAffine(
        image, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    return rotated, -angle


def denoise(image: np.ndarray) -> np.ndarray:
    return cv2.fastNlMeansDenoisingColored(image, None, 5, 5, 7, 15)


def preprocess(image: np.ndarray) -> tuple[np.ndarray, list[str]]:
    steps = []
    image, cropped = crop_to_document(image)
    if cropped:
        steps.append("cropped")
    image, angle = deskew(image)
    if angle:
        steps.append(f"deskewed {angle:.1f} deg")
    image = denoise(image)
    steps.append("denoised")
    return image, steps


def to_png(image: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("could not encode image")
    return bytes(buf.tobytes())
