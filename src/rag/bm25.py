"""Network-aware lexical tokenization for BM25 retrieval."""

import re
from typing import List


_TOKEN_PATTERN = re.compile(
    r"(?P<address>\b\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?\b)"
    r"|(?P<acl>\bacl(?:[\s_-]+)?\d+\b)"
    r"|(?P<interface>\b(?:"
    r"twentyfivegige|fortygigabitethernet|tengigabitethernet|gigabitethernet|"
    r"fastethernet|ethernet|port-channel|loopback|serial|tunnel|vlan|"
    r"gi|fa|te|eth|et|po|lo|se|tu"
    r")\s*\d+(?:/\d+)*(?:\.\d+)?\b)"
    r"|(?P<word>\b[a-z0-9]+(?:[._-][a-z0-9]+)*\b)",
    re.IGNORECASE,
)


def tokenize_network_text(text: str) -> List[str]:
    """Keep network identifiers whole while tokenizing ordinary text."""
    tokens = []
    for match in _TOKEN_PATTERN.finditer(text):
        token = match.group().lower()
        if match.lastgroup == "acl":
            number = re.search(r"\d+", token)
            if number is not None:
                tokens.extend((f"acl{number.group()}", number.group()))
        elif match.lastgroup == "interface":
            tokens.append(re.sub(r"\s+", "", token))
        else:
            tokens.append(token)
    return tokens
