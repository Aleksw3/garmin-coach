import logging
import threading
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from garmin_coach.version import Version

KEPT_ERRORS = 50
WATCHED_LOGGERS = ("", "uvicorn")


class ErrorEntry(BaseModel):
    at: datetime
    source: str
    message: str
    traceback: str | None = None


class ErrorLog:
    """The last errors the server logged, kept in a file so they outlast a restart."""

    def __init__(
        self,
        path: Path | None = None,
        version: Version | None = None,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.path = path
        self.version = version or Version()
        self.now = now
        self._lock = threading.Lock()
        self._entries: deque[ErrorEntry] = deque(self._stored(), maxlen=KEPT_ERRORS)

    def _stored(self) -> list[ErrorEntry]:
        if self.path is None or not self.path.exists():
            return []
        entries = []
        for line in self.path.read_text().splitlines():
            try:
                entries.append(ErrorEntry.model_validate_json(line))
            except ValueError:
                continue
        return entries

    def add(self, entry: ErrorEntry) -> None:
        with self._lock:
            self._entries.append(entry)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(
                    "".join(kept.model_dump_json() + "\n" for kept in self._entries)
                )

    def newest_first(self) -> list[ErrorEntry]:
        with self._lock:
            return list(reversed(self._entries))

    def report(self) -> str:
        version = self.version
        lines = [
            "Garmin coach error report",
            f"Made {self.now():%Y-%m-%d %H:%M:%S}",
            f"Version {version.commit or 'unknown'}"
            + (f" from {version.committed_at}, {version.subject}" if version.commit else ""),
        ]
        entries = self.newest_first()
        if not entries:
            lines.append("\nThe server has logged no errors.")
        for number, entry in enumerate(entries, start=1):
            lines.append(f"\n{number}. {entry.at:%Y-%m-%d %H:%M:%S} {entry.source}")
            lines.append(entry.message)
            if entry.traceback:
                lines.append(entry.traceback)
        return "\n".join(lines)


class ErrorLogHandler(logging.Handler):
    def __init__(self, errors: ErrorLog) -> None:
        super().__init__(level=logging.ERROR)
        self.errors = errors
        self.traceback_format = logging.Formatter()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.errors.add(
                ErrorEntry(
                    at=datetime.fromtimestamp(record.created),
                    source=record.name,
                    message=record.getMessage(),
                    traceback=self.traceback_format.formatException(record.exc_info)
                    if record.exc_info
                    else None,
                )
            )
        except Exception:
            self.handleError(record)


def watch_errors(errors: ErrorLog) -> Callable[[], None]:
    """uvicorn's loggers do not pass records to the root logger, so both get the handler."""
    handler = ErrorLogHandler(errors)
    loggers = [logging.getLogger(name) for name in WATCHED_LOGGERS]
    for logger in loggers:
        logger.addHandler(handler)

    def stop() -> None:
        for logger in loggers:
            logger.removeHandler(handler)

    return stop
