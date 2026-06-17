import shutil
import time
from pathlib import Path
from typing import Any, Optional

import win32com.client


class WordSession:
    def __init__(self, input_docx: str, output_docx: str, visible: bool = False, retries: int = 2):
        self.input_docx = Path(input_docx).resolve()
        self.output_docx = Path(output_docx).resolve()
        self.visible = visible
        self.retries = retries
        self.word_app: Optional[Any] = None
        self.doc: Optional[Any] = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close(save=exc_type is None)

    def open(self) -> Any:
        self.output_docx.parent.mkdir(parents=True, exist_ok=True)
        if self.input_docx != self.output_docx:
            shutil.copy2(self.input_docx, self.output_docx)

        self.word_app = win32com.client.DispatchEx("Word.Application")
        self.word_app.Visible = self.visible
        self.word_app.DisplayAlerts = False
        self.doc = self._retry(lambda: self.word_app.Documents.Open(str(self.output_docx)))
        return self.doc

    def save(self) -> None:
        if self.doc:
            self._retry(lambda: self.doc.Save())

    def close(self, save: bool = True) -> None:
        try:
            if self.doc:
                if save:
                    self.save()
                self.doc.Close(SaveChanges=save)
                self.doc = None
        finally:
            if self.word_app:
                self.word_app.Quit()
                self.word_app = None

    def _retry(self, fn):
        last_error = None
        for attempt in range(self.retries + 1):
            try:
                return fn()
            except Exception as exc:
                last_error = exc
                if attempt >= self.retries:
                    break
                time.sleep(0.4 * (attempt + 1))
        raise last_error
