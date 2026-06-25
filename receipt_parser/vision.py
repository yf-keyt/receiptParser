from __future__ import annotations

import json
from pathlib import Path
import subprocess

from .models import (
    BarcodePayload,
    BoundingBox,
    HelperMissingError,
    ImageQualityReport,
    OCRFailedError,
    OCRTextLine,
)


class VisionClient:
    def __init__(self, helper_path: Path | None = None) -> None:
        self.helper_path = helper_path or _default_helper_path()

    def scan(self, image_path: Path) -> tuple[ImageQualityReport, tuple[BarcodePayload, ...], tuple[OCRTextLine, ...]]:
        if not self.helper_path.exists():
            raise HelperMissingError(
                f"Vision helper не найден: {self.helper_path}. Сначала выполните: make build"
            )

        completed = subprocess.run(
            [str(self.helper_path), str(image_path)],
            check=False,
            capture_output=True,
            text=True,
        )

        if completed.returncode != 0:
            stderr = completed.stderr.strip()
            raise OCRFailedError(stderr or "Vision helper завершился с ошибкой")

        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise OCRFailedError(f"Vision helper вернул некорректный JSON: {exc}") from exc

        quality_payload = payload.get("quality") or {}
        quality = ImageQualityReport(
            width=int(payload.get("width") or 0),
            height=int(payload.get("height") or 0),
            sharpness_score=float(quality_payload.get("sharpnessScore") or 0),
            overexposed_pixel_ratio=float(quality_payload.get("overexposedPixelRatio") or 0),
            underexposed_pixel_ratio=float(quality_payload.get("underexposedPixelRatio") or 0),
            warnings=tuple(str(item) for item in quality_payload.get("warnings") or ()),
        )

        barcodes = tuple(
            BarcodePayload(
                symbology=str(item.get("symbology") or ""),
                payload=str(item.get("payload") or ""),
                confidence=float(item.get("confidence") or 0),
            )
            for item in payload.get("barcodes") or ()
            if item.get("payload")
        )

        lines = tuple(
            sorted(
                (_line_from_payload(item) for item in payload.get("lines") or () if item.get("text")),
                key=_line_sort_key,
            )
        )

        return quality, barcodes, lines


def _line_from_payload(payload: dict) -> OCRTextLine:
    box_payload = payload.get("boundingBox") or {}
    box = BoundingBox(
        x=float(box_payload.get("x") or 0),
        y=float(box_payload.get("y") or 0),
        width=float(box_payload.get("width") or 0),
        height=float(box_payload.get("height") or 0),
    )
    return OCRTextLine(
        text=str(payload.get("text") or ""),
        confidence=float(payload.get("confidence") or 0),
        bounding_box=box,
    )


def _line_sort_key(line: OCRTextLine) -> tuple[float, float, str]:
    if line.bounding_box is None:
        return (0, 0, line.text)
    return (-line.bounding_box.y, line.bounding_box.x, line.text)


def _default_helper_path() -> Path:
    return Path(__file__).resolve().parent.parent / "bin" / "receipt_vision"
