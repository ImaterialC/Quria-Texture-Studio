"""Background QThread worker for running Quria pipeline tasks without blocking the UI."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread


class TaskWorker(QThread):
    """Read the outcome on QThread.finished, after the callable has released its resources."""

    def __init__(self, task_name: str, fn: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self.task_name = task_name
        self._fn = fn
        self.result: Any = None
        self.error: Exception | None = None

    def run(self) -> None:
        try:
            self.result = self._fn()
        except Exception as err:
            self.error = err.with_traceback(None)
