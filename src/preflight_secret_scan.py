"""Offline scanner for credentials in case and knowledge-base text files."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = PROJECT_ROOT / "reports"
DEFAULT_TARGETS = (
    PROJECT_ROOT / "data" / "cases.csv",
    PROJECT_ROOT / "data" / "knowledge",
    PROJECT_ROOT / "packet_tracer" / "labs",
)
TEXT_EXTENSIONS = {
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".md",
    ".txt",
    ".cfg",
    ".conf",
    ".csv",
    ".toml",
    ".ini",
}
SKIP_DIRECTORIES = {
    ".git",
    ".venv",
    "__pycache__",
    "reports",
    "outputs",
    "embeddings",
    "venv",
    "node_modules",
    ".pytest_cache",
    ".tox",
    "build",
    "dist",
    "site-packages",
}
_PLACEHOLDERS = {
    "<redacted>",
    "redacted",
    "placeholder",
    "changeme",
    "change-me",
    "change_me",
    "dummy",
    "example",
    "******",
}
_ENV_LOOKUP = re.compile(
    r"(?i)(?:\$\{?[A-Z_][A-Z0-9_]*\}?|"
    r"\bos\.environ(?:\.get)?\s*[\[(]|\b(?:os\.)?getenv\s*\()"
)

_PATTERNS: Sequence[Tuple[str, re.Pattern[str], int]] = (
    (
        "openai_api_key",
        re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b"),
        0,
    ),
    (
        "aws_access_key_id",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        0,
    ),
    (
        "bearer_token",
        re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/-]{8,}=*)"),
        1,
    ),
    (
        "jwt",
        re.compile(
            r"\b(eyJ[A-Za-z0-9_-]{5,}\."
            r"[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,})\b"
        ),
        1,
    ),
    (
        "pem_private_key",
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE),
        0,
    ),
    (
        "credential_assignment",
        re.compile(
            r"""(?i)["']?(api[_-]?key|secret[_-]?key|access[_-]?token|"""
            r"""password|passwd|client[_-]?secret)["']?\s*[:=]\s*"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s,;#]+))"""
        ),
        2,
    ),
    (
        "enable_secret",
        re.compile(
            r"""(?im)\benable\s+secret(?:\s+\d+)?\s+"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "username_secret",
        re.compile(
            r"""(?im)\busername\s+\S+(?:\s+privilege\s+\d+)?\s+"""
            r"""(?:secret|password)(?:\s+\d+)?\s+"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "snmp_community",
        re.compile(
            r"""(?im)\bsnmp-server\s+community\s+"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "tacacs_key",
        re.compile(
            r"""(?im)\btacacs-server\s+key(?:\s+\d+)?\s+"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "tacacs_key",
        re.compile(
            r"""(?im)\btacacs\s+server\s+\S+\s+key(?:\s+\d+)?\s+"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "radius_key",
        re.compile(
            r"""(?im)\bradius-server\s+key(?:\s+\d+)?\s+"""
            r"""(?:"([^"\r\n]*)"|'([^'\r\n]*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "radius_key",
        re.compile(
            r"""(?im)\bradius\s+server\s+\S+\s+key(?:\s+\d+)?\s+"""
            r"""(?:"([^"\r\n]*)"|'([^']*)'|([^\s"'#]+))"""
        ),
        1,
    ),
    (
        "uri_credentials",
        re.compile(r"\b[a-z][a-z0-9+.-]*://[^:/@\s]+:([^@/\s?#]+)@", re.IGNORECASE),
        1,
    ),
)


def _is_placeholder_or_environment_lookup(value: str) -> bool:
    normalized = value.strip().strip("\"'`").casefold()
    if normalized in _PLACEHOLDERS or _ENV_LOOKUP.search(value):
        return True
    return bool(
        re.search(
            r"(?i)(?:^|[\s_<>*.-])"
            r"(?:redacted|placeholder|changeme|change-me|change_me|dummy|example)"
            r"(?:$|[\s_<>*.-])",
            normalized,
        )
    )


def _masked(value: str) -> str:
    compact = " ".join(value.split())
    if len(compact) <= 7:
        return "[REDACTED]"
    return f"{compact[:4]}...{compact[-2:]}"


def _candidate_for_match(match: re.Match[str], group: int) -> Optional[str]:
    if group == 0:
        return match.group(0)
    for index in range(group, match.re.groups + 1):
        value = match.group(index)
        if value is not None:
            return value
    return None


def _line_findings(line: str) -> List[Dict[str, str]]:
    findings = []
    seen = set()
    for category, pattern, group in _PATTERNS:
        for match in pattern.finditer(line):
            candidate = _candidate_for_match(match, group)
            if candidate is None or _is_placeholder_or_environment_lookup(candidate):
                continue
            signature = (category, candidate)
            if signature in seen:
                continue
            seen.add(signature)
            findings.append(
                {
                    "category": category,
                    "masked_match": _masked(candidate),
                }
            )
    return findings


def _discover_files(targets: Sequence[Path]) -> Tuple[List[Path], List[str]]:
    files = set()
    errors = []
    for target in targets:
        path = Path(target)
        if not path.exists():
            errors.append(f"Missing scan path: {path}")
            continue
        if path.is_symlink():
            continue
        if path.is_file():
            if path.suffix.casefold() in TEXT_EXTENSIONS:
                files.add(path.resolve())
            continue
        if not path.is_dir():
            continue

        for root, directories, filenames in os.walk(path, topdown=True, followlinks=False):
            directories[:] = sorted(
                directory
                for directory in directories
                if directory.casefold() not in SKIP_DIRECTORIES
                and not (Path(root) / directory).is_symlink()
            )
            for filename in filenames:
                candidate = Path(root) / filename
                if (
                    not candidate.is_symlink()
                    and candidate.suffix.casefold() in TEXT_EXTENSIONS
                ):
                    files.add(candidate.resolve())
    return sorted(files), errors


def scan_paths(targets: Sequence[Path]) -> Dict[str, Any]:
    """Scan selected text files and return findings with masked values only."""
    files, scan_errors = _discover_files(targets)
    findings = []
    for path in files:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as file:
                for line_number, line in enumerate(file, start=1):
                    for finding in _line_findings(line):
                        findings.append(
                            {
                                "path": _display_path(path),
                                "line": line_number,
                                **finding,
                            }
                        )
        except OSError as exc:
            scan_errors.append(
                f"Could not read {path} ({type(exc).__name__})"
            )

    return {
        "scanned_files": len(files),
        "finding_count": len(findings),
        "findings": findings,
        "scan_errors": scan_errors,
    }


def _display_path(path: Path) -> str:
    try:
        return path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(path)


def _resolve_json_report(path: Path) -> Path:
    supplied = Path(path)
    if supplied.is_absolute():
        resolved = supplied.resolve()
    elif supplied.parts and supplied.parts[0].casefold() == "reports":
        resolved = (PROJECT_ROOT / supplied).resolve()
    else:
        resolved = (REPORTS_DIR / supplied).resolve()
    try:
        resolved.relative_to(REPORTS_DIR.resolve())
    except ValueError as exc:
        raise ValueError("JSON reports must be written under the gitignored reports/ directory") from exc
    return resolved


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan case and networking knowledge files for unmasked credentials."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Files or directories to scan (defaults to the project cases and KB paths)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="Optional masked JSON report path, written under reports/",
    )
    args = parser.parse_args(argv)
    targets = args.paths or DEFAULT_TARGETS
    report = scan_paths(targets)
    if args.json_out is not None:
        try:
            output_path = _resolve_json_report(args.json_out)
        except ValueError as exc:
            parser.error(str(exc))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(report, indent=2, ensure_ascii=True))
    return 1 if report["finding_count"] or report["scan_errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
