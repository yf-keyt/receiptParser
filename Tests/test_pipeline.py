from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from receipt_parser.models import HelperMissingError, OCRTextLine
from receipt_parser.pipeline import ReceiptProcessingPipeline


class _FailingVisionClient:
    def scan(self, image_path: Path):
        raise HelperMissingError("helper missing")


class _TesseractClient:
    is_available = True

    def recognize(self, image_path: Path):
        return (
            OCRTextLine(text="Молоко Простоквашино 2 x 94,90 189,80", confidence=0.6),
            OCRTextLine(text="ИТОГО 189,80", confidence=0.6),
        )


class ReceiptProcessingPipelineTests(unittest.TestCase):
    def test_auto_falls_back_to_tesseract_when_vision_fails(self) -> None:
        with TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "receipt.png"
            image_path.write_bytes(b"not used by fake clients")

            result = ReceiptProcessingPipeline(
                vision_client=_FailingVisionClient(),
                tesseract_client=_TesseractClient(),
                ocr_backend="auto",
            ).process(image_path)

        self.assertEqual(result.ocr_backend, "tesseract")
        self.assertEqual(len(result.parsed.items), 1)
        self.assertTrue(any("Vision OCR/QR недоступен" in warning for warning in result.warnings))

    def test_tesseract_backend_does_not_require_working_vision(self) -> None:
        with TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "receipt.png"
            image_path.write_bytes(b"not used by fake clients")

            result = ReceiptProcessingPipeline(
                vision_client=_FailingVisionClient(),
                tesseract_client=_TesseractClient(),
                ocr_backend="tesseract",
            ).process(image_path)

        self.assertEqual(result.ocr_backend, "tesseract")
        self.assertEqual(result.parsed.validation.is_balanced, True)


if __name__ == "__main__":
    unittest.main()
