from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .models import OCRFailedError, OCRTextLine


class TesseractClient:
    def __init__(
        self,
        executable: str | None = None,
        languages: str = "rus+eng",
        psm: str = "6",
        converter_path: Path | None = None,
    ) -> None:
        self.executable = executable or shutil.which("tesseract")
        self.languages = languages
        self.psm = psm
        self.converter_path = converter_path or _default_converter_path()
        self._temporary_directories: list[TemporaryDirectory[str]] = []

    @property
    def is_available(self) -> bool:
        return bool(self.executable)

    def recognize(self, image_path: Path) -> tuple[OCRTextLine, ...]:
        if not self.executable:
            raise OCRFailedError(
                "Tesseract не установлен. Установите: brew install tesseract tesseract-lang"
            )

        completed = self._run_tesseract(image_path)
        lines = self._lines_from_stdout(completed.stdout) if completed.returncode == 0 else ()

        if completed.returncode != 0 or not lines:
            normalized_path = self._converted_png(image_path)
            if normalized_path is not None:
                completed = self._run_tesseract(normalized_path)
                lines = self._lines_from_stdout(completed.stdout) if completed.returncode == 0 else ()

        if completed.returncode != 0 or not lines:
            quicklook_path = self._quicklook_png(image_path)
            if quicklook_path is not None:
                completed = self._run_tesseract(quicklook_path)
                lines = self._lines_from_stdout(completed.stdout) if completed.returncode == 0 else ()

        if completed.returncode != 0:
            message = completed.stderr.strip() or "Tesseract завершился с ошибкой"
            raise OCRFailedError(message)

        return tuple(OCRTextLine(text=line, confidence=0.60) for line in lines)

    def _run_tesseract(self, image_path: Path) -> subprocess.CompletedProcess[str]:
        assert self.executable is not None
        return subprocess.run(
            [
                self.executable,
                str(image_path),
                "stdout",
                "-l",
                self.languages,
                "--psm",
                self.psm,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def _converted_png(self, image_path: Path) -> Path | None:
        if not self.converter_path.exists():
            return None

        tmpdir = TemporaryDirectory(prefix="receipt_parser_ocr_", dir="/private/tmp")
        output_path = Path(tmpdir.name) / "normalized.png"
        completed = subprocess.run(
            [str(self.converter_path), str(image_path), str(output_path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            tmpdir.cleanup()
            return None

        if not output_path.exists():
            tmpdir.cleanup()
            return None

        self._temporary_directories.append(tmpdir)
        return output_path

    def _quicklook_png(self, image_path: Path) -> Path | None:
        qlmanage = shutil.which("qlmanage")
        if not qlmanage:
            return None

        tmpdir = TemporaryDirectory(prefix="receipt_parser_ql_", dir="/private/tmp")
        completed = subprocess.run(
            [qlmanage, "-t", "-s", "3000", "-o", tmpdir.name, str(image_path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            tmpdir.cleanup()
            return None

        candidates = sorted(Path(tmpdir.name).glob("*"))
        if not candidates:
            tmpdir.cleanup()
            return None

        self._temporary_directories.append(tmpdir)
        return candidates[0]

    def _lines_from_stdout(self, stdout: str) -> tuple[str, ...]:
        return tuple(line.strip() for line in stdout.splitlines() if line.strip())


def _default_converter_path() -> Path:
    return Path(__file__).resolve().parent.parent / "bin" / "receipt_convert"
