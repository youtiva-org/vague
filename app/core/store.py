"""Process-local in-memory store of uploaded files. Demo only — no persistence."""
from threading import RLock
from typing import Any, Dict, List, Optional

_files: Dict[str, Dict[str, Any]] = {}
_order: List[str] = []
_lock = RLock()


def put_file(file_id: str, record: Dict[str, Any]) -> None:
    with _lock:
        _files[file_id] = record
        if file_id in _order:
            _order.remove(file_id)
        _order.append(file_id)


def get_file(file_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        if file_id == "latest":
            if not _order:
                return None
            return _files.get(_order[-1])
        return _files.get(file_id)


def list_files() -> List[Dict[str, Any]]:
    with _lock:
        return [
            {k: v for k, v in _files[fid].items() if k not in {"text", "df", "chunks"}}
            for fid in _order
            if fid in _files
        ]


def latest_id() -> Optional[str]:
    with _lock:
        return _order[-1] if _order else None
