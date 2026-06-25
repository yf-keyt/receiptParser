from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import re
from urllib.parse import parse_qs

from .decimal_utils import decimal_abs, format_money, parse_money, parse_quantity
from .models import (
    BarcodePayload,
    OCRTextLine,
    ParsedReceipt,
    ReceiptItem,
    ValidationReport,
)
from .store_names import normalize_store_name


MONEY_RE = re.compile(
    r"(?<!\d)(?:\d{1,3}(?:[\s\u00a0.]\d{3})+[,.]\d{2}|\d+[,.]\d{2})(?!\d)"
)
DATE_TEXT_RES = (
    re.compile(
        r"(?<!\d)(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{2,4})"
        r"(?:\s+(?P<hour>\d{1,2})[:.](?P<minute>\d{2})(?::\d{2})?)?(?!\d)"
    ),
    re.compile(
        r"(?<!\d)(?P<year>\d{4})[./-](?P<month>\d{1,2})[./-](?P<day>\d{1,2})"
        r"(?:[ T](?P<hour>\d{1,2})[:.](?P<minute>\d{2})(?::\d{2})?)?(?!\d)"
    ),
)

QUANTITY_RES = [
    re.compile(
        r"(?:кол\s*-?\s*во|к\s*-?\s*во|qty|quantity)\s*[:=]?\s*(\d+(?:[,.]\d{1,3})?)",
        re.IGNORECASE,
    ),
    re.compile(r"(\d+(?:[,.]\d{1,3})?)\s*(?:кг|kg|kr|ki|кi|кr)\b", re.IGNORECASE),
    re.compile(r"(\d+(?:[,.]\d{1,3})?)\s*(?:шт|штук|уп|упак|pcs?|wt|ut)\b", re.IGNORECASE),
    re.compile(r"(\d+(?:[,.]\d{1,3})?)\s*[xх*]\s*\d+[,.]\d{2}", re.IGNORECASE),
]

METADATA_KEYWORDS = (
    "итог",
    "итого",
    "к оплате",
    "всего",
    "сдача",
    "налич",
    "безнал",
    "безналич",
    "оплата карт",
    "оплата",
    "ндс",
    "скид",
    "касс",
    "смен",
    "чек",
    "приход",
    "фн",
    "фд",
    "фп",
    "инн",
    "кпп",
    "адрес",
    "тел",
    "сайт",
    "оператор",
    "рег.",
    "ofd",
    "офд",
    "налог",
    "дата",
    "время",
    "бонус",
    "баланс",
)

TOTAL_KEYWORDS = ("итог", "итого", "к оплате", "всего", "total")
ITEM_SECTION_END_KEYWORDS = (
    "баланс бонус",
    "бонус за",
    "скидка по",
    "скидка пенсион",
    "итог без",
    "безналич",
    "место расчетов",
    "место расчётов",
)
STORE_KEYWORDS = (
    "магазин",
    "маркет",
    "market",
    "супермаркет",
    "гипермаркет",
    "ооо",
    "ип ",
    "ао ",
    "пао",
    "зао",
    "пятерочка",
    "пятёрочка",
    "магнит",
    "перекресток",
    "перекрёсток",
    "чижик",
    "вкусвилл",
    "лента",
    "монетка",
    "ашан",
    "дикси",
    "окей",
    "metro",
    "spar",
    "fix price",
    "красный яр",
    "слата",
    "самбери",
    "азбука вкуса",
)


@dataclass(frozen=True)
class ParserConfig:
    balance_tolerance: Decimal = Decimal("1.00")


@dataclass(frozen=True)
class _PendingName:
    text: str
    confidence: float
    line_index: int


@dataclass(frozen=True)
class _AmountMatch:
    raw: str
    value: Decimal
    start: int
    end: int


class TextReceiptParser:
    def __init__(self, config: ParserConfig | None = None) -> None:
        self.config = config or ParserConfig()

    def parse(
        self,
        lines: list[OCRTextLine] | tuple[OCRTextLine, ...],
        barcodes: list[BarcodePayload] | tuple[BarcodePayload, ...] = (),
    ) -> ParsedReceipt:
        normalized_lines = [
            OCRTextLine(
                text=_normalize_spaces(line.text),
                confidence=line.confidence,
                bounding_box=line.bounding_box,
            )
            for line in lines
            if _normalize_spaces(line.text)
        ]
        store_name = _extract_store_name(normalized_lines)
        purchase_date = _extract_purchase_date(normalized_lines, barcodes)
        normalized_lines = _merge_split_quantity_total_lines(normalized_lines)
        item_lines = _select_item_lines(normalized_lines)
        has_item_table = item_lines is not normalized_lines

        items: list[ReceiptItem] = []
        warnings: list[str] = []
        pending_name: _PendingName | None = None
        detected_total: Decimal | None = _extract_detected_total(normalized_lines)
        spatial_items = _parse_spatial_table_items(item_lines) if has_item_table else []

        if spatial_items:
            items = list(spatial_items)
        else:
            for index, line in enumerate(item_lines):
                text = line.text
                lower = text.lower()
                amounts = _extract_money_values(text)

                if _is_total_line(lower, amounts):
                    detected_total = amounts[-1].value
                    continue

                item = self._build_item(line, index, amounts, pending_name)
                if item is not None:
                    items.append(item)
                    pending_name = None
                    continue

                if _is_likely_name_line(text):
                    pending_name = _PendingName(
                        text=_clean_name(text),
                        confidence=line.confidence,
                        line_index=index,
                    )

        if not items:
            warnings.append("Товарные позиции не найдены")

        validation = self._validate(items, detected_total)
        warnings.extend(validation.warnings)

        if barcodes:
            warnings.append("QR/barcode найден, но внешний фискальный провайдер не настроен")

        return ParsedReceipt(
            store_name=store_name,
            purchase_date=purchase_date,
            items=tuple(items),
            validation=validation,
            warnings=tuple(dict.fromkeys(warnings)),
        )

    def _build_item(
        self,
        line: OCRTextLine,
        index: int,
        amounts: list[_AmountMatch],
        pending_name: _PendingName | None,
    ) -> ReceiptItem | None:
        if not amounts:
            return None
        if _extract_purchase_date_from_text(line.text):
            return None
        if _is_receipt_summary_line(line.text.lower()):
            return None
        if pending_name is None and _is_name_with_embedded_measure(line.text, amounts):
            return None

        total = amounts[-1]
        if _is_metadata_line(line.text.lower()) and not _has_product_like_inline_name(line.text, amounts[0]):
            return None

        quantity = _extract_quantity(line.text) or Decimal("1")
        inline_name = _inline_name_before_first_amount(line.text, amounts[0])

        if pending_name is None and _is_weight_price_line(line.text, amounts):
            name = inline_name if inline_name and _is_valid_product_name(inline_name) else "товар на развес"
            confidence = line.confidence * 0.70
            source_lines = (line.text,)
        elif inline_name and _is_valid_product_name(inline_name):
            quantity_found = _extract_quantity(line.text) is not None
            confidence = line.confidence * (0.90 if quantity_found else 0.78)
            source_lines = (line.text,)
            name = inline_name
        elif pending_name and index - pending_name.line_index <= 2:
            name = pending_name.text
            confidence = min(line.confidence, pending_name.confidence) * 0.82
            source_lines = (pending_name.text, line.text)
        else:
            return None

        if not _is_valid_product_name(name) or total.value <= 0 or quantity <= 0:
            return None

        return ReceiptItem(
            name=name,
            package_quantity=quantity,
            total_cost=total.value,
            confidence=max(0.0, min(1.0, confidence)),
            source_lines=source_lines,
        )

    def _validate(
        self,
        items: list[ReceiptItem],
        detected_total: Decimal | None,
    ) -> ValidationReport:
        items_sum = sum((item.total_cost for item in items), Decimal("0"))

        if detected_total is None:
            return ValidationReport(
                detected_total=None,
                items_sum=items_sum,
                difference=None,
                is_balanced=None,
                warnings=("Итоговая сумма чека не найдена, сверка суммы позиций невозможна",),
            )

        difference = decimal_abs(items_sum - detected_total)
        is_balanced = difference <= self.config.balance_tolerance
        warnings: tuple[str, ...] = ()

        if not is_balanced:
            warnings = (
                "Сумма позиций "
                f"{format_money(items_sum)} не совпадает с итогом "
                f"{format_money(detected_total)}; разница {format_money(difference)}",
            )

        return ValidationReport(
            detected_total=detected_total,
            items_sum=items_sum,
            difference=difference,
            is_balanced=is_balanced,
            warnings=warnings,
        )


def _extract_money_values(text: str) -> list[_AmountMatch]:
    matches: list[_AmountMatch] = []
    for match in MONEY_RE.finditer(text):
        if _match_overlaps_date(text, match.start(), match.end()):
            continue
        value = parse_money(match.group(0))
        if value is None:
            continue
        matches.append(
            _AmountMatch(
                raw=match.group(0),
                value=value,
                start=match.start(),
                end=match.end(),
            )
        )
    return matches


def _extract_detected_total(lines: list[OCRTextLine]) -> Decimal | None:
    detected_total: Decimal | None = None

    for index, line in enumerate(lines):
        lower = line.text.lower()
        amounts = _extract_money_values(line.text)
        if amounts and _is_grand_total_line(lower):
            detected_total = amounts[-1].value
            continue
        if _is_grand_total_line(lower) and not _is_near_item_table_header(lines, index):
            for next_line in lines[index + 1 : index + 4]:
                next_amounts = _extract_money_values(next_line.text)
                if next_amounts:
                    detected_total = next_amounts[-1].value
                    break

    return detected_total


def _is_grand_total_line(lower: str) -> bool:
    if "итог без" in lower or "скид" in lower or "безнал" in lower:
        return False
    return re.search(r"(?:^|[^а-яa-z])итог(?:[^а-яa-z]|$)", lower) is not None


def _select_item_lines(lines: list[OCRTextLine]) -> list[OCRTextLine]:
    start = 0
    header_found = False

    for index in range(len(lines)):
        header_end = _item_table_header_end_index(lines, index)
        if header_end is not None:
            start = header_end + 1
            header_found = True
            break

    if not header_found:
        return lines

    end = len(lines)
    for index in range(start, len(lines)):
        if _is_item_section_end(lines[index].text.lower()):
            end = index
            break

    return lines[start:end]


def _item_table_header_end_index(lines: list[OCRTextLine], start: int) -> int | None:
    joined = ""
    for index in range(start, min(len(lines), start + 8)):
        joined = f"{joined} {lines[index].text.lower()}".strip()
        if _is_item_table_header(joined):
            return index
    return None


def _is_item_table_header(lower: str) -> bool:
    return "цена" in lower and "кол" in lower and "итог" in lower


def _is_item_section_end(lower: str) -> bool:
    return any(keyword in lower for keyword in ITEM_SECTION_END_KEYWORDS)


def _is_near_item_table_header(lines: list[OCRTextLine], index: int) -> bool:
    start = max(0, index - 4)
    end = min(len(lines), index + 5)
    window = " ".join(line.text.lower() for line in lines[start:end])
    return _is_item_table_header(window)


def _parse_spatial_table_items(lines: list[OCRTextLine]) -> list[ReceiptItem]:
    if not any(line.bounding_box is not None for line in lines):
        return []

    items: list[ReceiptItem] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not _is_spatial_product_name_line(line):
            index += 1
            continue

        block = [line]
        index += 1
        while index < len(lines):
            next_line = lines[index]
            if _is_item_section_end(next_line.text.lower()):
                break
            if _is_spatial_product_name_line(next_line):
                break
            block.append(next_line)
            index += 1

        item = _build_spatial_item(block)
        if item is not None:
            items.append(item)

    return items


def _is_spatial_product_name_line(line: OCRTextLine) -> bool:
    if line.bounding_box is None:
        return False
    if line.bounding_box.x > 0.48:
        return False

    text = line.text
    lower = text.lower()
    cleaned = _clean_name(text)

    if _is_item_section_end(lower) or _is_item_table_header(lower):
        return False
    if _is_receipt_summary_line(lower):
        return False
    if _extract_money_values(text):
        return False
    return _is_valid_product_name(cleaned)


def _build_spatial_item(block: list[OCRTextLine]) -> ReceiptItem | None:
    if not block:
        return None

    name_line = block[0]
    name = _clean_name(name_line.text)
    if not _is_valid_product_name(name):
        return None

    amount_lines = _spatial_amount_lines(block[1:])
    if not amount_lines:
        return None

    total = _select_spatial_total(amount_lines)
    if total is None or total[0] <= 0:
        return None

    quantity = _extract_quantity(" ".join(line.text for line in block[1:]))
    corrected_total = total[0]
    confidence = min(line.confidence for line in block)

    if quantity is None:
        inferred = _infer_quantity_and_total(total[0], amount_lines)
        if inferred is not None:
            quantity, corrected_total = inferred
            confidence *= 0.86
        else:
            quantity = Decimal("1")
            confidence *= 0.76

    if quantity <= 0:
        return None

    return ReceiptItem(
        name=name,
        package_quantity=quantity,
        total_cost=corrected_total,
        confidence=max(0.0, min(1.0, confidence)),
        source_lines=tuple(line.text for line in block),
    )


def _spatial_amount_lines(
    lines: list[OCRTextLine],
) -> list[tuple[Decimal, float | None, str]]:
    amount_lines: list[tuple[Decimal, float | None, str]] = []
    for line in lines:
        amounts = _extract_money_values(line.text)
        if not amounts:
            continue
        x = line.bounding_box.x if line.bounding_box is not None else None
        for amount in amounts:
            amount_lines.append((amount.value, x, line.text))
    return amount_lines


def _select_spatial_total(
    amount_lines: list[tuple[Decimal, float | None, str]],
) -> tuple[Decimal, float | None, str] | None:
    if not amount_lines:
        return None

    total_column = [
        amount_line
        for amount_line in amount_lines
        if amount_line[1] is not None and Decimal("0.54") <= Decimal(str(amount_line[1])) <= Decimal("0.68")
    ]
    if total_column:
        return min(total_column, key=lambda item: abs((item[1] or 0) - 0.59))

    return amount_lines[-1]


def _infer_quantity_and_total(
    total: Decimal,
    amount_lines: list[tuple[Decimal, float | None, str]],
) -> tuple[Decimal, Decimal] | None:
    if total <= 0:
        return None

    candidates = []
    for value, _x, _text in amount_lines:
        if value <= 0:
            continue
        if value > total + Decimal("0.05"):
            continue
        candidates.append(value)

    for unit_price in sorted(set(candidates)):
        ratio = total / unit_price
        nearest = ratio.to_integral_value(rounding=ROUND_HALF_UP)
        if nearest < 1 or nearest > 100:
            continue
        corrected_total = (unit_price * nearest).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if decimal_abs(corrected_total - total) <= Decimal("0.05"):
            return Decimal(nearest), corrected_total

    return None


def _extract_purchase_date(
    lines: list[OCRTextLine],
    barcodes: list[BarcodePayload] | tuple[BarcodePayload, ...],
) -> str | None:
    for barcode in barcodes:
        parsed = _extract_purchase_date_from_qr_payload(barcode.payload)
        if parsed:
            return parsed

    for line in lines:
        parsed = _extract_purchase_date_from_text(line.text)
        if parsed:
            return parsed

    return None


def _extract_purchase_date_from_qr_payload(payload: str) -> str | None:
    query = payload
    if "?" in query:
        query = query.split("?", 1)[1]

    values = parse_qs(query, keep_blank_values=False)
    raw_values = values.get("t") or values.get("date")
    if not raw_values:
        return None

    raw = raw_values[0]
    match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?)?", raw)
    if not match:
        return _extract_purchase_date_from_text(raw)

    year, month, day, hour, minute, _second = match.groups()
    return _format_date(day=day, month=month, year=year, hour=hour, minute=minute)


def _extract_purchase_date_from_text(text: str) -> str | None:
    for pattern in DATE_TEXT_RES:
        match = pattern.search(text)
        if not match:
            continue
        return _format_date(
            day=match.group("day"),
            month=match.group("month"),
            year=match.group("year"),
            hour=match.group("hour"),
            minute=match.group("minute"),
        )

    return None


def _match_overlaps_date(text: str, start: int, end: int) -> bool:
    for pattern in DATE_TEXT_RES:
        for match in pattern.finditer(text):
            if start < match.end() and end > match.start():
                return True
    return False


def _format_date(
    *,
    day: str,
    month: str,
    year: str,
    hour: str | None = None,
    minute: str | None = None,
) -> str | None:
    day_int = int(day)
    month_int = int(month)
    year_int = int(year)

    if year_int < 100:
        year_int += 2000 if year_int < 70 else 1900

    if not (1 <= day_int <= 31 and 1 <= month_int <= 12 and 2000 <= year_int <= 2099):
        return None

    formatted = f"{day_int:02d}.{month_int:02d}.{year_int:04d}"

    if hour is not None and minute is not None:
        hour_int = int(hour)
        minute_int = int(minute)
        if 0 <= hour_int <= 23 and 0 <= minute_int <= 59:
            formatted = f"{formatted} {hour_int:02d}:{minute_int:02d}"

    return formatted


def _extract_store_name(lines: list[OCRTextLine]) -> str | None:
    best_candidate: tuple[int, str] | None = None

    for index, line in enumerate(lines[:12]):
        text = _clean_store_name(line.text)
        lower = text.lower()

        if not _is_valid_store_candidate(text):
            continue
        if _extract_money_values(text) or _extract_purchase_date_from_text(text):
            continue
        if _is_metadata_line(lower) and not _has_store_keyword(lower):
            continue

        score = 100 - index
        if _has_store_keyword(lower):
            score += 100
        if _is_mostly_uppercase(text):
            score += 30
        if _next_lines_contain_fiscal_details(lines, index):
            score += 20
        if _next_lines_look_like_item_price(lines, index):
            score -= 80

        if best_candidate is None or score > best_candidate[0]:
            best_candidate = (score, text)

    if best_candidate is None or best_candidate[0] < 30:
        return None

    return normalize_store_name(best_candidate[1])


def _clean_store_name(raw: str) -> str:
    text = _normalize_spaces(raw)
    text = text.strip(" .,:;=-|*/\\")
    return _normalize_spaces(text)


def _is_valid_store_candidate(text: str) -> bool:
    letters = sum(1 for char in text if char.isalpha())
    digits = sum(1 for char in text if char.isdigit())
    return 2 <= letters and digits <= letters and 3 <= len(text) <= 80


def _has_store_keyword(lower: str) -> bool:
    return any(keyword in lower for keyword in STORE_KEYWORDS)


def _is_mostly_uppercase(text: str) -> bool:
    letters = [char for char in text if char.isalpha()]
    if len(letters) < 2:
        return False
    uppercase = sum(1 for char in letters if char.upper() == char)
    return uppercase / len(letters) >= 0.75


def _next_lines_contain_fiscal_details(lines: list[OCRTextLine], index: int) -> bool:
    window = " ".join(line.text.lower() for line in lines[index + 1 : index + 5])
    return any(keyword in window for keyword in ("инн", "кпп", "касс", "адрес", "чек"))


def _next_lines_look_like_item_price(lines: list[OCRTextLine], index: int) -> bool:
    for line in lines[index + 1 : index + 3]:
        if _extract_money_values(line.text) and (
            _extract_quantity(line.text) is not None or _is_money_only_line(line.text)
        ):
            return True
    return False


def _merge_split_quantity_total_lines(lines: list[OCRTextLine]) -> list[OCRTextLine]:
    merged: list[OCRTextLine] = []
    index = 0

    while index < len(lines):
        current = lines[index]
        current_amounts = _extract_money_values(current.text)

        if (
            index + 1 < len(lines)
            and len(current_amounts) == 1
            and _extract_quantity(current.text) is not None
            and _is_money_only_line(lines[index + 1].text)
        ):
            next_line = lines[index + 1]
            merged.append(
                OCRTextLine(
                    text=f"{current.text} {next_line.text}",
                    confidence=min(current.confidence, next_line.confidence),
                    bounding_box=current.bounding_box,
                )
            )
            index += 2
            continue

        merged.append(current)
        index += 1

    return merged


def _is_money_only_line(text: str) -> bool:
    amounts = _extract_money_values(text)
    if len(amounts) != 1:
        return False

    without_amount = MONEY_RE.sub("", text)
    remainder = re.sub(r"[\s\u00a0=:+\-*/|.,;()]+", "", without_amount)
    return remainder == ""


def _extract_quantity(text: str) -> Decimal | None:
    for pattern in QUANTITY_RES:
        match = pattern.search(text)
        if not match:
            continue
        value = parse_quantity(match.group(1))
        if value is not None and _is_reasonable_quantity(value, match.group(0)):
            return value
    return None


def _is_reasonable_quantity(value: Decimal, raw_match: str) -> bool:
    lower = raw_match.lower()
    if any(unit in lower for unit in ("кг", "kg", "kr", "ki", "кi", "кr")):
        return Decimal("0.001") <= value <= Decimal("100")
    if any(unit in lower for unit in ("шт", "штук", "уп", "pcs")):
        return Decimal("0.001") <= value <= Decimal("100")
    return Decimal("0.001") <= value <= Decimal("1000")


def _inline_name_before_first_amount(text: str, first_amount: _AmountMatch) -> str | None:
    if first_amount.start <= 0:
        return None
    name = _clean_name(text[: first_amount.start])
    return name or None


def _has_product_like_inline_name(text: str, first_amount: _AmountMatch) -> bool:
    inline_name = _inline_name_before_first_amount(text, first_amount)
    return bool(inline_name and _is_valid_product_name(inline_name))


def _is_total_line(lower: str, amounts: list[_AmountMatch]) -> bool:
    return bool(amounts and any(keyword in lower for keyword in TOTAL_KEYWORDS))


def _is_metadata_line(lower: str) -> bool:
    return any(keyword in lower for keyword in METADATA_KEYWORDS)


def _is_receipt_summary_line(lower: str) -> bool:
    return _is_metadata_line(lower) or _is_item_section_end(lower)


def _is_likely_name_line(text: str) -> bool:
    cleaned = _clean_name(text)
    amounts = _extract_money_values(text)
    return (
        _is_valid_product_name(cleaned)
        and (not amounts or _is_name_with_embedded_measure(text, amounts))
        and not _is_metadata_line(text.lower())
    )


def _is_name_with_embedded_measure(text: str, amounts: list[_AmountMatch]) -> bool:
    if len(amounts) != 1:
        return False
    if amounts[0].value >= Decimal("5"):
        return False
    if _extract_quantity(text) is not None:
        return False
    return _has_product_like_text(text)


def _is_weight_price_line(text: str, amounts: list[_AmountMatch]) -> bool:
    return len(amounts) >= 2 and _extract_quantity(text) is not None and re.search(
        r"(?:кг|kg|kr|ki|кi|кr)", text, re.IGNORECASE
    ) is not None


def _has_product_like_text(text: str) -> bool:
    letters = sum(1 for char in text if char.isalpha())
    return letters >= 4


def _is_valid_product_name(text: str) -> bool:
    letters = sum(1 for char in text if char.isalpha())
    digits = sum(1 for char in text if char.isdigit())
    return letters >= 2 and letters >= digits and len(text) >= 3


def _clean_name(raw: str) -> str:
    text = _normalize_spaces(raw)
    text = re.sub(r"^\d+[.)\-:]*\s*", "", text)
    text = re.sub(r"\s+\d+(?:[,.]\d{1,3})?\s*[xх*]?\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:шт|штук|уп|упак|pcs?)\b", "", text, flags=re.IGNORECASE)
    text = text.strip(" .,:;=-|*/\\")
    return _normalize_spaces(text)


def _normalize_spaces(text: str) -> str:
    return " ".join(text.replace("\u00a0", " ").split())
