"""Background QThread worker for running Quria pipeline tasks without blocking the UI."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class TaskWorker(QThread):
    """Execute a callable on a background Qt thread and emit result or error."""

    finished_ok = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, task_name: str, fn: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self.task_name = task_name
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
            self.finished_ok.emit(self.task_name, result)
        except Exception as err:
            self.failed.emit(self.task_name, str(err))
