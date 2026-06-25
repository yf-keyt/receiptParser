from __future__ import annotations

from decimal import Decimal
import unittest

from receipt_parser.models import (
    BarcodePayload,
    BoundingBox,
    OCRTextLine,
    ParsedReceipt,
    ReceiptItem,
    ValidationReport,
)
from receipt_parser.parser import TextReceiptParser
from receipt_parser.writer import ReceiptTextWriter


class TextReceiptParserTests(unittest.TestCase):
    def _parsed_receipt(self, items: tuple[ReceiptItem, ...]) -> ParsedReceipt:
        return ParsedReceipt(
            store_name="МАГАЗИН ТЕСТ",
            purchase_date="14.06.2026 11:17",
            items=items,
            validation=ValidationReport(
                detected_total=None,
                items_sum=sum((item.total_cost for item in items), Decimal("0")),
                difference=None,
                is_balanced=None,
            ),
        )

    def test_parses_inline_item_lines(self) -> None:
        lines = [
            OCRTextLine(text="Молоко Простоквашино 2 x 94,90 189,80"),
            OCRTextLine(text="Хлеб Дарницкий 54.99"),
            OCRTextLine(text="ИТОГО 244.79"),
        ]

        receipt = TextReceiptParser().parse(lines)

        self.assertEqual(len(receipt.items), 2)
        self.assertEqual(receipt.items[0].name, "Молоко Простоквашино")
        self.assertEqual(receipt.items[0].package_quantity, Decimal("2"))
        self.assertEqual(receipt.items[0].total_cost, Decimal("189.80"))
        self.assertEqual(receipt.items[1].name, "Хлеб Дарницкий")
        self.assertTrue(receipt.validation.is_balanced)

    def test_extracts_store_and_purchase_date(self) -> None:
        lines = [
            OCRTextLine(text="МАГАЗИН ТЕСТ"),
            OCRTextLine(text="ИНН 1234567890"),
            OCRTextLine(text="Дата 14.06.2026 11:17"),
            OCRTextLine(text="Молоко Простоквашино 2 x 94,90 189,80"),
            OCRTextLine(text="ИТОГО 189,80"),
        ]

        receipt = TextReceiptParser().parse(lines)

        self.assertEqual(receipt.store_name, "магазин тест")
        self.assertEqual(receipt.purchase_date, "14.06.2026 11:17")
        self.assertEqual(len(receipt.items), 1)
        self.assertTrue(receipt.validation.is_balanced)

    def test_extracts_purchase_date_from_qr_payload(self) -> None:
        lines = [
            OCRTextLine(text="Молоко Простоквашино 189,80"),
            OCRTextLine(text="ИТОГО 189,80"),
        ]

        receipt = TextReceiptParser().parse(
            lines,
            barcodes=[
                BarcodePayload(
                    symbology="QR",
                    payload="t=20260614T1117&s=189.80&fn=1&i=2&fp=3&n=1",
                    confidence=1.0,
                )
            ],
        )
        self.assertEqual(receipt.purchase_date, "14.06.2026 11:17")

    def test_parses_name_and_price_on_separate_lines(self) -> None:
        lines = [
            OCRTextLine(text="Сыр Российский 45%"),
            OCRTextLine(text="1 шт 249,50"),
            OCRTextLine(text="К оплате 249,50"),
        ]

        receipt = TextReceiptParser().parse(lines)

        self.assertEqual(len(receipt.items), 1)
        self.assertEqual(receipt.items[0].name, "Сыр Российский 45%")
        self.assertEqual(receipt.items[0].package_quantity, Decimal("1"))
        self.assertEqual(receipt.items[0].total_cost, Decimal("249.50"))
        self.assertTrue(receipt.validation.is_balanced)

    def test_skips_metadata_and_reports_unbalanced_total(self) -> None:
        lines = [
            OCRTextLine(text="ИНН 1234567890"),
            OCRTextLine(text="КАССА 1"),
            OCRTextLine(text="Яблоки Голден"),
            OCRTextLine(text="0,500 x 120,00 60,00"),
            OCRTextLine(text="ИТОГО 100,00"),
        ]

        receipt = TextReceiptParser().parse(lines)

        self.assertEqual(len(receipt.items), 1)
        self.assertEqual(receipt.items[0].name, "Яблоки Голден")
        self.assertEqual(receipt.items[0].package_quantity, Decimal("0.500"))
        self.assertFalse(receipt.validation.is_balanced)
        self.assertTrue(receipt.validation.warnings)

    def test_parses_split_quantity_price_and_total_lines(self) -> None:
        lines = [
            OCRTextLine(text="Молоко Простоквашино"),
            OCRTextLine(text="2 x 94,90"),
            OCRTextLine(text="= 189,80"),
            OCRTextLine(text="ИТОГО 189,80"),
        ]

        receipt = TextReceiptParser().parse(lines)

        self.assertEqual(len(receipt.items), 1)
        self.assertEqual(receipt.items[0].name, "Молоко Простоквашино")
        self.assertEqual(receipt.items[0].package_quantity, Decimal("2"))
        self.assertEqual(receipt.items[0].total_cost, Decimal("189.80"))
        self.assertTrue(receipt.validation.is_balanced)

    def test_renders_text_output(self) -> None:
        writer = ReceiptTextWriter(include_header=True)
        output = writer.render(
            self._parsed_receipt(
            (
                ReceiptItem(
                    name="Молоко | тест",
                    package_quantity=Decimal("2"),
                    total_cost=Decimal("189.8"),
                    confidence=0.9,
                ),
            )
            )
        )

        self.assertIn("дата покупки: 14.06.2026 11:17", output)
        self.assertIn("магазин: магазин тест", output)
        self.assertIn("название | количество упаковок | итоговая стоимость", output)
        self.assertIn("молоко / тест | 2 | 189.80", output)

    def test_normalizes_popular_store_name(self) -> None:
        receipt = TextReceiptParser().parse(
            [
                OCRTextLine(text="(4) МАГНИТ"),
                OCRTextLine(text="ЦЕНА ЦЕНА СО СКИДКОЙ КОЛ-ВО ИТОГ"),
                OCRTextLine(text="СЛОБОДА Майонез Провансаль Сметанный 67% 375Г"),
                OCRTextLine(text="139.99 119.99 шт. 239.98"),
                OCRTextLine(text="ИТОГ 239.98"),
            ]
        )

        self.assertEqual(receipt.store_name, "магнит")

    def test_uses_last_amount_for_discount_price_line(self) -> None:
        receipt = TextReceiptParser().parse(
            [
                OCRTextLine(text="ЦЕНА ЦЕНА СО СКИДКОЙ КОЛ-ВО ИТОГ"),
                OCRTextLine(text="СЛОБОДА Майонез Провансаль Сметанный 67% 375Г"),
                OCRTextLine(text="139.99 119.99 шт. 239.98"),
                OCRTextLine(text="ИТОГ 239.98"),
            ]
        )

        self.assertEqual(len(receipt.items), 1)
        self.assertEqual(receipt.items[0].total_cost, Decimal("239.98"))

    def test_parses_weight_item_total_not_price_per_kg(self) -> None:
        receipt = TextReceiptParser().parse(
            [
                OCRTextLine(text="ЦЕНА ЦЕНА СО СКИДКОЙ КОЛ-ВО ИТОГ"),
                OCRTextLine(text="386.91 0.222кг 85.89"),
                OCRTextLine(text="ИТОГ 85.89"),
            ]
        )

        self.assertEqual(len(receipt.items), 1)
        self.assertEqual(receipt.items[0].name, "товар на развес")
        self.assertEqual(receipt.items[0].package_quantity, Decimal("0.222"))
        self.assertEqual(receipt.items[0].total_cost, Decimal("85.89"))

    def test_stops_before_discounts_and_payment_summary(self) -> None:
        receipt = TextReceiptParser().parse(
            [
                OCRTextLine(text="ЦЕНА ЦЕНА СО СКИДКОЙ КОЛ-ВО ИТОГ"),
                OCRTextLine(text="СЛОБОДА Майонез Провансаль Сметанный 67% 375Г"),
                OCRTextLine(text="139.99 119.99 шт. 239.98"),
                OCRTextLine(text="БАЛАНС БОНУСОВ 22.6"),
                OCRTextLine(text="СКИДКА 162.61"),
                OCRTextLine(text="БЕЗНАЛИЧНЫМ 239.98"),
            ]
        )

        self.assertEqual(len(receipt.items), 1)
        self.assertEqual(receipt.items[0].total_cost, Decimal("239.98"))

    def test_parses_spatial_vision_table_columns(self) -> None:
        receipt = TextReceiptParser().parse(
            [
                OCRTextLine(text="ЦЕНА", bounding_box=BoundingBox(0.72, 0.10, 0.06, 0.02)),
                OCRTextLine(text="ЦЕНА СО СКИДКОЙ", bounding_box=BoundingBox(0.42, 0.11, 0.16, 0.02)),
                OCRTextLine(text="КОЛ-ВО", bounding_box=BoundingBox(0.51, 0.12, 0.08, 0.02)),
                OCRTextLine(text="ИТОГ", bounding_box=BoundingBox(0.59, 0.13, 0.06, 0.02)),
                OCRTextLine(
                    text="СЛОБОДА Майонез Провансаль Сметанный 67% 375Г",
                    bounding_box=BoundingBox(0.20, 0.20, 0.26, 0.02),
                ),
                OCRTextLine(text="139.99", bounding_box=BoundingBox(0.72, 0.21, 0.07, 0.02)),
                OCRTextLine(text="119.99", bounding_box=BoundingBox(0.43, 0.22, 0.07, 0.02)),
                OCRTextLine(text="239.99", bounding_box=BoundingBox(0.59, 0.23, 0.07, 0.02)),
                OCRTextLine(text="ЧЕСНОК 1КГ™", bounding_box=BoundingBox(0.20, 0.30, 0.18, 0.02)),
                OCRTextLine(text="429.90", bounding_box=BoundingBox(0.72, 0.31, 0.07, 0.02)),
                OCRTextLine(text="386.91", bounding_box=BoundingBox(0.43, 0.32, 0.07, 0.02)),
                OCRTextLine(text="85.89", bounding_box=BoundingBox(0.59, 0.33, 0.06, 0.02)),
                OCRTextLine(text="0.222КГ", bounding_box=BoundingBox(0.51, 0.34, 0.07, 0.02)),
                OCRTextLine(text="ИТОГ"),
                OCRTextLine(text="325.87"),
            ]
        )

        self.assertEqual(len(receipt.items), 2)
        self.assertEqual(receipt.items[0].package_quantity, Decimal("2"))
        self.assertEqual(receipt.items[0].total_cost, Decimal("239.98"))
        self.assertEqual(receipt.items[1].name, "ЧЕСНОК 1КГ™")
        self.assertEqual(receipt.items[1].package_quantity, Decimal("0.222"))
        self.assertEqual(receipt.items[1].total_cost, Decimal("85.89"))
        self.assertTrue(receipt.validation.is_balanced)

    def test_normalizes_regional_store_name(self) -> None:
        receipt = TextReceiptParser().parse(
            [
                OCRTextLine(text="ООО Супермаркет Красный Яр"),
                OCRTextLine(text="ИНН 1234567890"),
                OCRTextLine(text="Хлеб 49.99"),
                OCRTextLine(text="ИТОГО 49.99"),
            ]
        )

        self.assertEqual(receipt.store_name, "красный яр")


if __name__ == "__main__":
    unittest.main()
