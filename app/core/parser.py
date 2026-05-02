"""Parse the 5 HTML-comment tags out of a model response.

Format (exact):
    <visible reply text>
    <!--RESPONSE:same text again-->
    <!--EXTRACTION:[{"qid": "...", "answer": "..."}]-->
    <!--ASKED:field_id_or_null-->
    <!--PENDING_CONFIRM:service_id_or_null-->
    <!--SERVICE:null OR {"service_id": "X", "args": {...}}-->
"""
import json
import re
from typing import Any, Dict, List, Optional

_TAG_RE = re.compile(r"<!--([A-Z_]+):(.*?)-->", re.DOTALL)


def _parse_json_or_null(raw: str) -> Any:
    raw = (raw or "").strip()
    if not raw or raw.lower() == "null":
        return None
    try:
        return json.loads(raw)
    except Exception:
        return raw


def _strip_visible(full: str) -> str:
    """Anything before the first `<!--`."""
    idx = full.find("<!--")
    if idx == -1:
        return full.strip()
    return full[:idx].strip()


def parse_response_tag(full: str) -> Dict[str, Any]:
    """Return a dict with keys: answer, extraction, asked, pending_confirm, service_call."""
    visible = _strip_visible(full)

    tags: Dict[str, str] = {}
    for m in _TAG_RE.finditer(full):
        tags[m.group(1)] = m.group(2)

    response_text = (tags.get("RESPONSE") or visible or "").strip()
    extraction = _parse_json_or_null(tags.get("EXTRACTION", "[]")) or []
    if not isinstance(extraction, list):
        extraction = []
    asked = _parse_json_or_null(tags.get("ASKED", "null"))
    pending_confirm = _parse_json_or_null(tags.get("PENDING_CONFIRM", "null"))
    service_raw = _parse_json_or_null(tags.get("SERVICE", "null"))

    service_call: Optional[Dict[str, Any]] = None
    if isinstance(service_raw, dict) and service_raw.get("service_id"):
        service_call = {
            "service_id": str(service_raw.get("service_id")),
            "args": service_raw.get("args") or {},
        }

    return {
        "answer": response_text or visible,
        "visible": visible,
        "extraction": extraction,
        "asked": asked,
        "pending_confirm": pending_confirm,
        "service_call": service_call,
    }


def split_visible_and_tail(full: str) -> Dict[str, str]:
    """Return {'visible': ..., 'tail': ...} for debugging / logging."""
    idx = full.find("<!--")
    if idx == -1:
        return {"visible": full, "tail": ""}
    return {"visible": full[:idx], "tail": full[idx:]}
