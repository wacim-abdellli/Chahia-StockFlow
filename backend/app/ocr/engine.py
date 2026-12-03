"""Local OCR engine abstraction with thread-safe PaddleOCR implementation."""

import io
import os
import threading
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
from PIL import Image

_OCR_INIT_LOCK = threading.Lock()
_OCR_EXEC_LOCK = threading.Lock()


@dataclass(frozen=True)
class OcrToken:
    """Single detected text span with bounding polygon and confidence."""

    text: str
    confidence: float
    bbox: list[list[float]] = field(default_factory=list)

    @property
    def center_y(self) -> float:
        if not self.bbox:
            return 0.0
        return sum(pt[1] for pt in self.bbox) / len(self.bbox)

    @property
    def min_x(self) -> float:
        if not self.bbox:
            return 0.0
        return min(pt[0] for pt in self.bbox)

    @property
    def height(self) -> float:
        if not self.bbox:
            return 20.0
        ys = [pt[1] for pt in self.bbox]
        return max(1.0, max(ys) - min(ys))


@dataclass(frozen=True)
class OcrOutput:
    """Structured OCR engine response stored in `ocr_results`."""

    engine_name: str
    engine_version: str
    tokens: list[OcrToken]
    raw_payload: dict[str, Any]


class OcrEngine(Protocol):
    """Protocol implemented by local OCR backends (PaddleOCR, test fixtures)."""

    def extract(self, image_bytes: bytes) -> OcrOutput:
        """Run OCR on preprocessed image bytes."""
        ...


class PaddleOcrEngine:
    """Thread-safe local PaddleOCR engine wrapper (French/Latin recognition)."""

    def __init__(self, lang: str = "fr") -> None:
        self.lang = lang
        self._ocr = None
        self._version = "unknown"

    def _ensure_loaded(self) -> Any:
        if self._ocr is not None:
            return self._ocr
        with _OCR_INIT_LOCK:
            if self._ocr is not None:
                return self._ocr
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            os.environ.setdefault("FLAGS_use_mkldnn", "0")
            import paddleocr  # noqa: PLC0415
            from paddleocr import PaddleOCR  # noqa: PLC0415

            self._version = getattr(paddleocr, "__version__", "unknown")
            try:
                self._ocr = PaddleOCR(
                    lang=self.lang,
                    use_doc_orientation_classify=False,
                    use_doc_unwarping=False,
                    use_textline_orientation=True,
                    enable_mkldnn=False,
                )
            except TypeError:
                self._ocr = PaddleOCR(lang=self.lang, use_angle_cls=True, show_log=False)
            return self._ocr

    def extract(self, image_bytes: bytes) -> OcrOutput:
        ocr = self._ensure_loaded()
        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = np.array(img.convert("RGB"))

        tokens: list[OcrToken] = []
        raw_items: list[dict[str, Any]] = []

        with _OCR_EXEC_LOCK:
            if hasattr(ocr, "predict"):
                results = ocr.predict(rgb)
                for page_res in results or []:
                    texts = page_res.get("rec_texts", []) if isinstance(page_res, dict) else []
                    scores = page_res.get("rec_scores", []) if isinstance(page_res, dict) else []
                    polys = page_res.get("dt_polys", []) if isinstance(page_res, dict) else []
                    for idx, text in enumerate(texts):
                        conf = float(scores[idx]) if idx < len(scores) else 0.0
                        poly = (
                            polys[idx].tolist()
                            if idx < len(polys) and hasattr(polys[idx], "tolist")
                            else []
                        )
                        cleaned = str(text).strip()
                        if cleaned:
                            tokens.append(OcrToken(text=cleaned, confidence=conf, bbox=poly))
                            raw_items.append({"text": cleaned, "confidence": conf, "bbox": poly})
            else:
                results = ocr.ocr(rgb, cls=True)
                for line_group in results or []:
                    for item in line_group or []:
                        poly, (text, conf) = item
                        cleaned = str(text).strip()
                        if cleaned:
                            bbox = [[float(p[0]), float(p[1])] for p in poly]
                            tokens.append(OcrToken(text=cleaned, confidence=float(conf), bbox=bbox))
                            raw_items.append(
                                {"text": cleaned, "confidence": float(conf), "bbox": bbox}
                            )

        return OcrOutput(
            engine_name="paddleocr",
            engine_version=self._version,
            tokens=tokens,
            raw_payload={"lang": self.lang, "items": raw_items},
        )


_default_engine: OcrEngine | None = None


def get_ocr_engine() -> OcrEngine:
    """Return shared lazy-loaded, thread-safe PaddleOCR engine instance."""
    global _default_engine
    if _default_engine is None:
        with _OCR_INIT_LOCK:
            if _default_engine is None:
                _default_engine = PaddleOcrEngine(lang="fr")
    return _default_engine
