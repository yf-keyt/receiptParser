# Receipt Parser

CLI-программа для macOS, которая принимает фото или скан чека, извлекает OCR/QR/barcode через Apple Vision и записывает позиции в `.txt`:

```txt
Дата покупки: 14.06.2026 11:17
Магазин: МАГАЗИН ТЕСТ

Название | Количество упаковок | Итоговая стоимость
Молоко Простоквашино 3.2% | 2 | 189.80
Хлеб Дарницкий | 1 | 54.99
```

## Требования

- macOS 13+
- Python 3.11+
- Xcode Command Line Tools с `clang`
- Tesseract + русский language pack для надежного OCR русских чеков

Установка OCR для русских чеков:

```bash
brew install tesseract tesseract-lang
```

Apple Vision helper используется для QR/barcode и базовой проверки качества изображения. В режиме `auto` текст сначала пробуется через Vision, затем программа переходит на Tesseract, если Vision не дал OCR-строк.

## Сборка

```bash
make build
```

Опционально установить CLI-команду в текущее Python-окружение:

```bash
python3 -m pip install -e .
receipt-parser --doctor
```

## Запуск

Проверить окружение:

```bash
python3 -m receipt_parser --doctor
```

```bash
python3 -m receipt_parser "/path/to/receipt.png" --output "/path/to/items.txt"
```

Принудительно через Tesseract:

```bash
python3 -m receipt_parser "/path/to/receipt.png" --ocr-backend tesseract --output "/path/to/items.txt"
```

С диагностикой:

```bash
python3 -m receipt_parser "/path/to/receipt.png" \
  --output "/path/to/items.txt" \
  --diagnostics "/path/to/diagnostics.json"
```

Если `--output` не указан, файл будет создан рядом с изображением с суффиксом `_items.txt`.

## Что важно

OCR не дает 100% гарантии на плохих сканах. Программа:

- проверяет базовое качество изображения;
- извлекает QR/barcode, если он есть;
- распознает текст через Vision/Tesseract;
- извлекает дату покупки и магазин;
- парсит товарные позиции;
- валидирует сумму позиций против итоговой суммы, если итог найден;
- пишет предупреждения в консоль и в JSON-диагностику.

Для официальной проверки фискальных данных по QR нужен легальный источник/API и учетные данные. В текущей версии QR извлекается и сохраняется в диагностике, но внешний фискальный провайдер не вызывается.

## Тесты

```bash
make test
```
