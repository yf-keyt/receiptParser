from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class BoundingBox:
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class OCRTextLine:
    text: str
    confidence: float = 1.0
    bounding_box: BoundingBox | None = None


@dataclass(frozen=True)
class BarcodePayload:
    symbology: str
    payload: str
    confidence: float


@dataclass(frozen=True)
class ReceiptItem:
    name: str
    package_quantity: Decimal
    total_cost: Decimal
    confidence: float
    source_lines: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ImageQualityReport:
    width: int
    height: int
    sharpness_score: float
    overexposed_pixel_ratio: float
    underexposed_pixel_ratio: float
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_acceptable(self) -> bool:
        return not self.warnings


@dataclass(frozen=True)
class ValidationReport:
    detected_total: Decimal | None
    items_sum: Decimal
    difference: Decimal | None
    is_balanced: bool | None
    warnings: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ParsedReceipt:
    store_name: str | None
    purchase_date: str | None
    items: tuple[ReceiptItem, ...]
    validation: ValidationReport
    warnings: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ProcessingResult:
    input_path: str
    ocr_backend: str
    quality: ImageQualityReport
    barcodes: tuple[BarcodePayload, ...]
    ocr_lines: tuple[OCRTextLine, ...]
    parsed: ParsedReceipt
    warnings: tuple[str, ...] = field(default_factory=tuple)


class ReceiptParserError(RuntimeError):
    """Base error for expected receipt parser failures."""


class HelperMissingError(ReceiptParserError):
    pass


class OCRFailedError(ReceiptParserError):
    pass


class NoTextRecognizedError(ReceiptParserError):
    pass


class NoItemsParsedError(ReceiptParserError):
    pass


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if hasattr(value, "__dataclass_fields__"):
        return {
            key: to_jsonable(getattr(value, key))
            for key in value.__dataclass_fields__
        }
    if isinstance(value, tuple | list):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    return value
