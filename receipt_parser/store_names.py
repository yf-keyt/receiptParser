from __future__ import annotations

import re


CHAIN_ALIASES: dict[str, tuple[str, ...]] = {
    "магнит": ("магнит", "нагнит", "мгнит", "магниг", "magnit"),
    "пятёрочка": ("пятёрочка", "пятерочка", "пятерка", "pyaterochka"),
    "перекрёсток": ("перекрёсток", "перекресток", "perekrestok"),
    "чижик": ("чижик", "chizhik"),
    "дикси": ("дикси", "dixy", "dixie"),
    "лента": ("лента", "lenta"),
    "монетка": ("монетка", "monetka"),
    "ашан": ("ашан", "auchan", "атак"),
    "metro": ("metro", "метро"),
    "окей": ("окей", "o'key", "okey"),
    "да!": ("да!",),
    "вкусвилл": ("вкусвилл", "вкус вилл", "vkusvill"),
    "верный": ("верный", "verny"),
    "spar": ("spar", "спар", "eurospar", "евроспар"),
    "fix price": ("fix price", "фикс прайс", "fixprice"),
    "ярче!": ("ярче", "ярче!"),
    "светофор": ("светофор", "svetofor"),
    "маяк": ("маяк",),
    "глобус": ("глобус", "globus"),
    "виктория": ("виктория", "victoria"),
    "мираторг": ("мираторг", "miratorg"),
    "красный яр": ("красный яр", "красныйяр", "krasny yar"),
    "слата": ("слата", "slata"),
    "самбери": ("самбери", "samberi"),
    "азбука вкуса": ("азбука вкуса", "azbuka vkusa"),
    "бахетле": ("бахетле", "bakhetle", "bahetle"),
    "мария-ра": ("мария-ра", "мария ра", "maria-ra", "mariya-ra"),
    "командор": ("командор", "komandor"),
    "табрис": ("табрис", "tabris"),
    "бристоль": ("бристоль", "bristol"),
    "красное & белое": (
        "красное & белое",
        "красное и белое",
        "красное белое",
        "krasnoe beloe",
    ),
}


def normalize_store_name(raw: str | None) -> str | None:
    if raw is None:
        return None

    cleaned = _normalize_text(raw)
    if not cleaned:
        return None

    for canonical, aliases in CHAIN_ALIASES.items():
        if any(alias in cleaned for alias in aliases):
            return canonical

    return cleaned


def _normalize_text(text: str) -> str:
    text = text.casefold().replace("ё", "е")
    text = re.sub(r"^\s*[\[(]?\d+[\])]?\s*", "", text)
    text = re.sub(r"[^0-9a-zа-яё!+'& -]+", " ", text)
    text = " ".join(text.split())
    return text.strip(" -")
