from __future__ import annotations

from pathlib import Path

from .models import (
    ImageQualityReport,
    NoItemsParsedError,
    NoTextRecognizedError,
    ReceiptParserError,
    ProcessingResult,
)
from .parser import TextReceiptParser
from .tesseract_ocr import TesseractClient
from .vision import VisionClient


class ReceiptProcessingPipeline:
    def __init__(
        self,
        vision_client: VisionClient | None = None,
        tesseract_client: TesseractClient | None = None,
        parser: TextReceiptParser | None = None,
        ocr_backend: str = "auto",
    ) -> None:
        if ocr_backend not in {"auto", "vision", "tesseract"}:
            raise ValueError(f"Неверный OCR backend: {ocr_backend}")
        self.vision_client = vision_client or VisionClient()
        self.tesseract_client = tesseract_client or TesseractClient()
        self.parser = parser or TextReceiptParser()
        self.ocr_backend = ocr_backend

    def process(self, image_path: Path) -> ProcessingResult:
        if not image_path.exists():
            raise FileNotFoundError(f"Файл не найден: {image_path}")

        quality = _unknown_quality()
        barcodes = ()
        vision_lines = ()
        pipeline_warnings: list[str] = []

        try:
            quality, barcodes, vision_lines = self.vision_client.scan(image_path)
        except (OSError, ReceiptParserError) as exc:
            if self.ocr_backend == "vision":
                raise
            pipeline_warnings.append(f"Vision OCR/QR недоступен: {exc}")
            quality = _unknown_quality((pipeline_warnings[-1],))

        lines = vision_lines
        backend_used = "vision"

        if self.ocr_backend == "tesseract":
            lines = self.tesseract_client.recognize(image_path)
            backend_used = "tesseract"
        elif self.ocr_backend == "auto" and not vision_lines and self.tesseract_client.is_available:
            lines = self.tesseract_client.recognize(image_path)
            backend_used = "tesseract"

        if not lines:
            install_hint = (
                " Установите Tesseract для русских чеков: brew install tesseract tesseract-lang"
                if self.ocr_backend == "auto"
                else ""
            )
            raise NoTextRecognizedError(f"OCR не распознал текст на изображении.{install_hint}")

        parsed = self.parser.parse(lines, barcodes)
        if not parsed.items:
            raise NoItemsParsedError("Не удалось распарсить товарные позиции")

        warnings = tuple(
            sorted(
                set(
                    list(quality.warnings)
                    + list(parsed.warnings)
                    + pipeline_warnings
                )
            )
        )

        return ProcessingResult(
            input_path=str(image_path),
            ocr_backend=backend_used,
            quality=quality,
            barcodes=barcodes,
            ocr_lines=lines,
            parsed=parsed,
            warnings=warnings,
        )


def _unknown_quality(warnings: tuple[str, ...] = ()) -> ImageQualityReport:
    return ImageQualityReport(
        width=0,
        height=0,
        sharpness_score=0,
        overexposed_pixel_ratio=0,
        underexposed_pixel_ratio=0,
        warnings=warnings,
    )
