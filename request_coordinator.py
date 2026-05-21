"""
请求协调器：管理单并发请求与最新待处理请求。
"""
import threading
from typing import Optional, Tuple


PendingRequest = Tuple[str, str]


class RequestCoordinator:
    """线程安全的请求状态协调器。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._in_flight = False
        self._pending: Optional[PendingRequest] = None

    def submit_or_queue(self, compact_text: str, ocr_text: str) -> bool:
        with self._lock:
            if self._in_flight:
                self._pending = (compact_text, ocr_text)
                return False
            self._in_flight = True
            return True

    def finish_and_get_pending(self) -> Optional[PendingRequest]:
        with self._lock:
            self._in_flight = False
            pending = self._pending
            self._pending = None
            return pending

    def clear(self):
        with self._lock:
            self._in_flight = False
            self._pending = None
