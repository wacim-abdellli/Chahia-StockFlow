"""OpenCV preprocessing pipeline for captured Bon de sortie images."""

import io
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps

MAX_OCR_DIMENSION = 1280  # Downscale huge phone camera photos for fast CPU OCR
MAX_DECODE_PIXELS = 40_000_000


@dataclass(frozen=True)
class PreprocessedImageResult:
    """Output of OpenCV preprocessing alongside geometric diagnostics."""

    png_bytes: bytes
    original_width: int
    original_height: int
    processed_width: int
    processed_height: int
    perspective_applied: bool
    skew_angle_deg: float


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 corner points as top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _downscale_if_needed(image: np.ndarray, max_dim: int = MAX_OCR_DIMENSION) -> np.ndarray:
    """Resize high-megapixel phone captures down to a fast OCR-friendly resolution."""
    h, w = image.shape[:2]
    longest = max(h, w)
    if longest <= max_dim:
        return image
    scale = max_dim / float(longest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)


def _detect_and_warp_document(image: np.ndarray) -> tuple[np.ndarray, bool]:
    """Detect outer document boundary (>=55% frame area) and apply 4-point warp."""
    height, width = image.shape[:2]
    image_area = float(height * width)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < image_area * 0.55 or area > image_area * 0.98:
            continue
        peri = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
        if len(approx) == 4:
            pts = _order_quad_points(approx.reshape(4, 2).astype("float32"))
            (tl, tr, br, bl) = pts
            max_w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
            max_h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
            if max_w < 200 or max_h < 200:
                continue
            dst = np.array(
                [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                dtype="float32",
            )
            matrix = cv2.getPerspectiveTransform(pts, dst)
            warped = cv2.warpPerspective(image, matrix, (max_w, max_h))
            return warped, True
    return image, False


def _estimate_and_correct_skew(gray: np.ndarray) -> tuple[np.ndarray, float]:
    """Estimate mild skew angle in OpenCV 4.x using foreground coordinates and deskew."""
    inverted = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    nonzero = cv2.findNonZero(thresh)
    if nonzero is None or len(nonzero) < 50:
        return gray, 0.0

    rect = cv2.minAreaRect(nonzero)
    raw_angle = float(rect[2])
    box_w, box_h = rect[1]

    # OpenCV 4.5+ returns angle in (0, 90]. Normalize relative to nearest horizontal axis.
    if raw_angle > 45.0:
        angle = raw_angle - 90.0
    else:
        angle = raw_angle
    # If the detected box is taller than wide at ~0 deg, flip sign appropriately
    if box_w < box_h and abs(angle) > 45.0:
        angle = -(90.0 - abs(angle))

    # Only apply subtle deskew corrections to avoid rotating valid portrait/landscape forms
    if abs(angle) < 0.5 or abs(angle) > 15.0:
        return gray, 0.0

    h, w = gray.shape[:2]
    center = (w // 2, h // 2)
    rot_mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        gray,
        rot_mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, round(angle, 2)


def rotate_image_bytes_clockwise(raw_bytes: bytes, degrees: int, output_format: str = "JPEG") -> bytes:
    """Apply EXIF orientation and rotate image clockwise by a multiple of 90 degrees."""
    normalized = degrees % 360
    if normalized not in {0, 90, 180, 270}:
        raise ValueError("rotate_deg must be 0, 90, 180, or 270")
    previous_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_DECODE_PIXELS
    try:
        with Image.open(io.BytesIO(raw_bytes)) as pil_img:
            if pil_img.width * pil_img.height > MAX_DECODE_PIXELS:
                raise ValueError("Image exceeds safe pixel count")
            transposed = ImageOps.exif_transpose(pil_img)
            rgb_img = transposed.convert("RGB")
            if normalized:
                rgb_img = rgb_img.rotate(-normalized, expand=True)
            out = io.BytesIO()
            fmt = "PNG" if output_format.upper() == "PNG" else "JPEG"
            save_kwargs = {"quality": 90} if fmt == "JPEG" else {}
            rgb_img.save(out, format=fmt, **save_kwargs)
            return out.getvalue()
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max


def preprocess_bon_image(raw_bytes: bytes) -> PreprocessedImageResult:
    """Normalize EXIF, downscale high-res camera shots, warp document, deskew, and enhance."""
    previous_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_DECODE_PIXELS
    try:
        with Image.open(io.BytesIO(raw_bytes)) as pil_img:
            orig_w, orig_h = pil_img.size
            if orig_w * orig_h > MAX_DECODE_PIXELS:
                raise ValueError("Image exceeds safe pixel count")
            transposed = ImageOps.exif_transpose(pil_img)
            rgb_img = transposed.convert("RGB")
            orig_w, orig_h = rgb_img.size
            # Downscale via PIL first to avoid giant NumPy/OpenCV intermediate buffers
            if max(orig_w, orig_h) > MAX_OCR_DIMENSION:
                rgb_img.thumbnail((MAX_OCR_DIMENSION, MAX_OCR_DIMENSION), Image.Resampling.LANCZOS)
            bgr = cv2.cvtColor(np.array(rgb_img), cv2.COLOR_RGB2BGR)
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max

    warped, perspective_applied = _detect_and_warp_document(bgr)
    warped = _downscale_if_needed(warped, MAX_OCR_DIMENSION)

    # Enhance luminance contrast via LAB CLAHE to keep handwritten ink legible
    lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB)
    l_channel, a_channel, b_channel = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced_l = clahe.apply(l_channel)
    enhanced_bgr = cv2.cvtColor(cv2.merge((enhanced_l, a_channel, b_channel)), cv2.COLOR_LAB2BGR)

    gray = cv2.cvtColor(enhanced_bgr, cv2.COLOR_BGR2GRAY)
    deskewed_gray, skew_angle = _estimate_and_correct_skew(gray)
    denoised = cv2.bilateralFilter(deskewed_gray, d=5, sigmaColor=35, sigmaSpace=35)

    ok, encoded = cv2.imencode(".png", denoised)
    if not ok:
        raise RuntimeError("Failed to encode preprocessed image to PNG")

    proc_h, proc_w = denoised.shape[:2]
    return PreprocessedImageResult(
        png_bytes=encoded.tobytes(),
        original_width=orig_w,
        original_height=orig_h,
        processed_width=proc_w,
        processed_height=proc_h,
        perspective_applied=perspective_applied,
        skew_angle_deg=skew_angle,
    )
