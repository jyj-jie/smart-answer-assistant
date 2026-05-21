"""
运行时设置快照模块
"""
import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class RuntimeSnapshot:
    interval: float
    lang: str
    ocr_mode: str
    choice_only: bool


class RuntimeSettings:
    """线程安全的运行时设置快照。"""

    def __init__(
        self,
        interval: float = 0.2,
        lang: str = "chi_sim",
        ocr_mode: str = "auto",
        choice_only: bool = True,
    ):
        self._lock = threading.Lock()
        self._snapshot = RuntimeSnapshot(
            interval=self._sanitize_interval(interval),
            lang=self._sanitize_lang(lang),
            ocr_mode=self._sanitize_mode(ocr_mode),
            choice_only=choice_only,
        )

    @staticmethod
    def _sanitize_interval(value) -> float:
        try:
            interval = float(value)
            return interval if interval >= 0.2 else 0.2
        except (TypeError, ValueError):
            return 0.2

    @staticmethod
    def _sanitize_lang(value) -> str:
        text = str(value or "").strip()
        return text or "chi_sim"

    @staticmethod
    def _sanitize_mode(value) -> str:
        mode = str(value or "").strip().lower()
        return mode if mode in ("auto", "fast", "accurate") else "auto"

    def sync(self, interval_value, lang_value, mode_value, choice_only_value):
        snapshot = RuntimeSnapshot(
            interval=self._sanitize_interval(interval_value),
            lang=self._sanitize_lang(lang_value),
            ocr_mode=self._sanitize_mode(mode_value),
            choice_only=bool(choice_only_value),
        )
        with self._lock:
            self._snapshot = snapshot

    def get_snapshot(self):
        with self._lock:
            s = self._snapshot
        return (s.interval, s.lang, s.ocr_mode, s.choice_only)

    def get_interval(self) -> float:
        with self._lock:
            return self._snapshot.interval
