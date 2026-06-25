from __future__ import annotations

from decimal import Decimal, InvalidOperation


def parse_money(token: str) -> Decimal | None:
    return _parse_decimal(token, max_fraction_digits=2, require_fraction=True)


def parse_quantity(token: str) -> Decimal | None:
    return _parse_decimal(token, max_fraction_digits=3, require_fraction=False)


def format_money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):.2f}"


def format_quantity(value: Decimal) -> str:
    normalized = value.normalize()
    if normalized == normalized.to_integral():
        return str(normalized.quantize(Decimal("1")))
    return format(normalized, "f")


def decimal_abs(value: Decimal) -> Decimal:
    return -value if value < 0 else value


def _parse_decimal(
    token: str,
    *,
    max_fraction_digits: int,
    require_fraction: bool,
) -> Decimal | None:
    cleaned = "".join(
        char
        for char in token.replace(" ", "").replace("\u00a0", "")
        if char.isdigit() or char in ",."
    )
    if not cleaned:
        return None

    separator_positions = [
        index for index, char in enumerate(cleaned) if char in ",."
    ]

    if separator_positions:
        last_separator = separator_positions[-1]
        integer = "".join(char for char in cleaned[:last_separator] if char.isdigit())
        fraction = "".join(char for char in cleaned[last_separator + 1 :] if char.isdigit())

        if fraction and len(fraction) <= max_fraction_digits:
            normalized = f"{integer}.{fraction}"
        elif require_fraction:
            return None
        else:
            normalized = "".join(char for char in cleaned if char.isdigit())
    else:
        if require_fraction:
            return None
        normalized = cleaned

    try:
        return Decimal(normalized)
    except InvalidOperation:
        return None
