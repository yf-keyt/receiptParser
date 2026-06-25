from __future__ import annotations

from pathlib import Path

from .decimal_utils import format_money, format_quantity
from .models import ParsedReceipt, ReceiptItem


class ReceiptTextWriter:
    def __init__(self, include_header: bool = True) -> None:
        self.include_header = include_header

    def render(self, receipt: ParsedReceipt) -> str:
        lines: list[str] = []
        lines.append(f"дата покупки: {_sanitize(receipt.purchase_date or 'не найдена')}")
        lines.append(f"магазин: {_sanitize(receipt.store_name or 'не найден')}")
        lines.append("")

        if self.include_header:
            lines.append("название | количество упаковок | итоговая стоимость")

        lines.extend(self._render_item_lines(receipt.items))

        return "\n".join(lines) + "\n"

    def write(self, receipt: ParsedReceipt, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self.render(receipt), encoding="utf-8")

    def _render_item_lines(self, items: tuple[ReceiptItem, ...] | list[ReceiptItem]) -> list[str]:
        lines: list[str] = []
        for item in items:
            lines.append(
                " | ".join(
                    (
                        _sanitize(item.name),
                        format_quantity(item.package_quantity),
                        format_money(item.total_cost),
                    )
                )
            )
        return lines


def _sanitize(value: str) -> str:
    return value.replace("\n", " ").replace("|", "/").strip().casefold()
