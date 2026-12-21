"""Load Markdown networking references and split them into traceable chunks."""

import hashlib
import re
from pathlib import Path
from typing import List, Tuple

from .models import KnowledgeChunk


class KnowledgeIngestor:
    """Ingest Markdown knowledge documents using heading-aware chunking."""

    @staticmethod
    def load_chunks(
        root: str,
        max_chars: int = 1200,
        source_prefix: str = "",
    ) -> List[KnowledgeChunk]:
        """Read Markdown files recursively and return heading-aware text chunks."""
        root_path = Path(root)
        if not root_path.is_dir():
            raise FileNotFoundError(f"Knowledge directory not found: {root_path}")
        if max_chars < 1:
            raise ValueError("max_chars must be greater than zero")

        chunks = []
        for path in sorted(root_path.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            relative_path = path.relative_to(root_path).as_posix()
            source_path = (
                f"{source_prefix.rstrip('/')}/{relative_path}"
                if source_prefix
                else relative_path
            )
            title = path.stem.replace("_", " ").replace("-", " ").title()
            for section, content in KnowledgeIngestor._sections(text):
                for position, piece in enumerate(
                    KnowledgeIngestor._split_content(content, max_chars), start=1
                ):
                    chunk_id = hashlib.sha256(
                        f"{source_path}\0{section}\0{position}\0{piece}".encode("utf-8")
                    ).hexdigest()[:16]
                    chunks.append(
                        KnowledgeChunk(
                            chunk_id=chunk_id,
                            source_path=source_path,
                            title=title,
                            section=section,
                            content=piece,
                        )
                    )
        return chunks

    @staticmethod
    def load_project_chunks(
        project_root: str,
        max_chars: int = 1200,
    ) -> List[KnowledgeChunk]:
        """Load reference guides and detailed Packet Tracer lab Markdown."""
        root = Path(project_root)
        knowledge_root = root / "data" / "knowledge"
        packet_artifacts = {}
        if knowledge_root.is_dir():
            for path in sorted(knowledge_root.glob("*.pkt")):
                match = re.match(r"(C\d{3})_", path.name)
                if match:
                    packet_artifacts.setdefault(match.group(1), []).append(
                        path.relative_to(root).as_posix()
                    )

        chunks = []
        for relative_root in ("data/knowledge", "packet_tracer/labs"):
            document_root = root.joinpath(*relative_root.split("/"))
            if not document_root.is_dir():
                continue
            source_chunks = KnowledgeIngestor.load_chunks(
                str(document_root),
                max_chars=max_chars,
                source_prefix=relative_root,
            )
            for chunk in source_chunks:
                match = re.search(r"C\d{3}", Path(chunk.source_path).name)
                if relative_root == "packet_tracer/labs" and match:
                    chunk.case_id = match.group()
                    chunk.related_artifacts = packet_artifacts.get(match.group(), [])
            chunks.extend(source_chunks)

        if not chunks:
            raise FileNotFoundError(
                f"No Markdown knowledge documents found under {root}"
            )
        return chunks

    @staticmethod
    def _sections(text: str) -> List[Tuple[str, str]]:
        headings: List[str] = []
        section_lines: List[str] = []
        sections: List[Tuple[str, str]] = []

        def flush() -> None:
            content = "\n".join(section_lines).strip()
            if content:
                sections.append((" > ".join(headings) or "Introduction", content))
            section_lines.clear()

        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                heading_marker, _, heading_text = stripped.partition(" ")
                if heading_text and set(heading_marker) == {"#"}:
                    flush()
                    level = len(heading_marker)
                    headings[:] = headings[: level - 1]
                    headings.append(heading_text.strip())
                    continue
            section_lines.append(line)
        flush()
        return sections

    @staticmethod
    def _split_content(content: str, max_chars: int) -> List[str]:
        paragraphs = [part.strip() for part in content.split("\n\n") if part.strip()]
        chunks: List[str] = []
        current = ""

        for paragraph in paragraphs:
            segments = [
                paragraph[start : start + max_chars]
                for start in range(0, len(paragraph), max_chars)
            ]
            for segment in segments:
                candidate = f"{current}\n\n{segment}".strip() if current else segment
                if len(candidate) <= max_chars:
                    current = candidate
                    continue
                if current:
                    chunks.append(current)
                current = segment

        if current:
            chunks.append(current)
        return chunks
