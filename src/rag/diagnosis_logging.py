"""Append-only diagnosis logging with sensitive-value redaction."""

import hashlib
import json
import re
import warnings
from pathlib import Path
from typing import Any, Dict


_REDACTED = "[REDACTED]"
_SENSITIVE_KEYS = re.compile(
    r"(?:api.?key|access.?token|auth.?token|authorization|password|passwd|secret|"
    r"credential|private.?key|snmp.?community|community.?string|"
    r"community|username|password.?hash|passhash)",
    re.IGNORECASE,
)
_TEXT_PATTERNS = (
    (
        re.compile(
            r"(?i)(\bauthorization\s*:\s*(?:basic|bearer)\s+)[^\s,;]+"
        ),
        r"\g<1>" + _REDACTED,
    ),
    (
        re.compile(
            r"(?im)(\bsnmp-server\s+community\s+)(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>" + _REDACTED,
    ),
    (
        re.compile(
            r"(?im)(\busername\s+)\S+"
            r"(\s+(?:(?:privilege\s+\d+\s+)?(?:secret|password)\s+\d*\s*))"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>" + _REDACTED + r"\g<2>" + _REDACTED,
    ),
    (
        re.compile(r"(?im)(\busername\s+)\S+"),
        r"\g<1>" + _REDACTED,
    ),
    (
        re.compile(
            r"(?im)(\b(?:enable\s+)?(?:secret|password)\s+\d*\s*)"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>" + _REDACTED,
    ),
    (
        re.compile(
            r"(?im)(\b(?:password|passwd|secret)\s+(?:\d+\s+)?)"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>" + _REDACTED,
    ),
    (
        re.compile(
            r"(?i)(\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|"
            r"secret|credential|private[_-]?key|snmp[_-]?community|"
            r"community[_-]?string|password[_-]?hash|passhash)\b\s*[:=]\s*)"
            r"(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
        ),
        r"\g<1>" + _REDACTED,
    ),
    (
        re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{20,})\b"),
        _REDACTED,
    ),
)


def redact_sensitive_text(value: str) -> str:
    """Redact common credential forms while retaining surrounding context."""
    redacted = value
    for pattern, replacement in _TEXT_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def redact_sensitive_data(value: Any) -> Any:
    """Recursively redact sensitive mapping values and strings."""
    if isinstance(value, dict):
        return {
            key: (
                _REDACTED
                if isinstance(key, str) and _SENSITIVE_KEYS.search(key)
                else redact_sensitive_data(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, tuple):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value


def build_index_version(retriever: Any, embedding_model: str) -> str:
    """Fingerprint the in-memory retrieval configuration and indexed records."""
    manifest = {
        "embedding_model": embedding_model,
        "search_mode": retriever.search_mode,
        "case_ids": sorted(case.case_id for case in retriever.cases),
        "knowledge_chunks": sorted(
            (
                chunk.chunk_id,
                chunk.source_path,
                chunk.title,
                chunk.section,
                chunk.content,
            )
            for chunk in retriever.knowledge_chunks
        ),
    }
    encoded = json.dumps(manifest, sort_keys=True, ensure_ascii=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


class DiagnosisRunLogger:
    """Append one sanitized JSON object per diagnosis request."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def append(self, record: Dict[str, Any]) -> None:
        """Append a record, raising any serialization or filesystem failure."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        safe_record = redact_sensitive_data(record)
        serialized = json.dumps(safe_record, ensure_ascii=True, separators=(",", ":"))
        with self.path.open("a", encoding="utf-8") as file:
            file.write(serialized + "\n")

    def append_safely(self, record: Dict[str, Any]) -> bool:
        """Append with a visible warning instead of interrupting diagnosis."""
        try:
            self.append(record)
        except Exception as exc:
            warnings.warn(
                "Could not append diagnosis JSONL record "
                f"({type(exc).__name__}); diagnosis will continue.",
                RuntimeWarning,
                stacklevel=2,
            )
            return False
        return True
