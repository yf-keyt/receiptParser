from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
import subprocess

from .models import ReceiptParserError, to_jsonable
from .pipeline import ReceiptProcessingPipeline
from .vision import VisionClient
from .writer import ReceiptTextWriter


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.doctor:
        return _doctor()

    if not args.image:
        parser.error("нужно указать путь к изображению или --doctor")

    image_path = Path(args.image).expanduser().resolve()
    output_path = (
        Path(args.output).expanduser().resolve()
        if args.output
        else image_path.with_name(f"{image_path.stem}_items.txt")
    )

    try:
        result = ReceiptProcessingPipeline(ocr_backend=args.ocr_backend).process(image_path)
        ReceiptTextWriter(include_header=not args.no_header).write(
            result.parsed,
            output_path,
        )

        if args.diagnostics:
            diagnostics_path = Path(args.diagnostics).expanduser().resolve()
            diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
            diagnostics_path.write_text(
                json.dumps(to_jsonable(result), ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )

        print(f"TXT создан: {output_path}")
        print(f"OCR backend: {result.ocr_backend}")
        if result.warnings:
            print("Предупреждения:")
            for warning in result.warnings:
                print(f"- {warning}")
        return 0
    except (OSError, ReceiptParserError, ValueError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="receipt-parser",
        description="Парсит фото/скан чека и записывает товарные позиции в TXT.",
    )
    parser.add_argument("image", nargs="?", help="Путь к изображению чека")
    parser.add_argument("-o", "--output", help="Путь к TXT-файлу результата")
    parser.add_argument("--diagnostics", help="Путь к JSON-файлу диагностики")
    parser.add_argument("--doctor", action="store_true", help="Проверить окружение без запуска OCR")
    parser.add_argument(
        "--ocr-backend",
        choices=("auto", "vision", "tesseract"),
        default="auto",
        help="OCR backend: auto, vision или tesseract",
    )
    parser.add_argument("--no-header", action="store_true", help="Не писать заголовок в TXT")
    return parser


def _doctor() -> int:
    helper_path = VisionClient().helper_path
    tesseract_path = shutil.which("tesseract")
    has_tesseract = bool(tesseract_path)
    has_russian = _has_tesseract_language(tesseract_path, "rus") if tesseract_path else False

    print("Receipt Parser doctor")
    print(f"Vision helper: {'OK' if helper_path.exists() else 'MISSING'} ({helper_path})")
    print(f"Tesseract: {'OK' if has_tesseract else 'MISSING'} ({tesseract_path or 'not found'})")
    print(f"Tesseract rus: {'OK' if has_russian else 'MISSING'}")

    if not helper_path.exists():
        print("Предупреждение: QR/barcode и проверка качества недоступны до `make build`.")

    if has_tesseract and has_russian:
        print("OCR русских чеков: OK")
        return 0

    print("OCR русских чеков: MISSING")
    print("Установите: brew install tesseract tesseract-lang")
    return 1


def _has_tesseract_language(tesseract_path: str | None, language: str) -> bool:
    if not tesseract_path:
        return False

    completed = subprocess.run(
        [tesseract_path, "--list-langs"],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        return False

    return language in set(completed.stdout.splitlines())
