"""Runbook ingestion, semantic chunking, and vector RAG retrieval (ADR-001)."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


@dataclass
class RunbookChunk:
    """A semantic chunk of an SRE runbook with source attribution."""

    chunk_id: str
    runbook_name: str
    section_title: str
    content: str
    diagnostic_commands: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert chunk to dictionary."""
        return {
            "chunk_id": self.chunk_id,
            "runbook_name": self.runbook_name,
            "section_title": self.section_title,
            "content": self.content,
            "diagnostic_commands": self.diagnostic_commands,
        }


class RunbookIndex:
    """Vector index for indexing and semantically retrieving SRE runbook procedures."""

    def __init__(self, runbooks_dir: Path | str | None = None) -> None:
        """Initialize runbook index."""
        if runbooks_dir is None:
            self.runbooks_dir = Path(__file__).parent / "runbooks"
        else:
            self.runbooks_dir = Path(runbooks_dir)

        self.chunks: list[RunbookChunk] = []
        self.vectorizer: TfidfVectorizer | None = None
        self.tfidf_matrix: np.ndarray | None = None
        self.is_indexed = False

        if self.runbooks_dir.exists():
            self.build_index()

    def build_index(self) -> None:
        """Parse runbook markdown files and build the vector search index."""
        self.chunks = []
        md_files = sorted(self.runbooks_dir.glob("*.md"))

        for file_path in md_files:
            runbook_name = file_path.stem
            text = file_path.read_text(encoding="utf-8")
            file_chunks = self._chunk_markdown(runbook_name, text)
            self.chunks.extend(file_chunks)

        if not self.chunks:
            self.is_indexed = False
            return

        corpus = [f"{c.runbook_name} {c.section_title} {c.content}" for c in self.chunks]
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words="english",
            max_features=5000,
        )
        self.tfidf_matrix = self.vectorizer.fit_transform(corpus)
        self.is_indexed = True

    def _chunk_markdown(self, runbook_name: str, text: str) -> list[RunbookChunk]:
        """Split markdown text into semantic sections by headers."""
        chunks = []
        sections = re.split(r"(?m)^##\s+", text)

        # Title section
        title_match = re.search(r"^#\s+(.+)$", sections[0], re.MULTILINE)
        doc_title = title_match.group(1).strip() if title_match else runbook_name

        for sec in sections[1:]:
            lines = sec.strip().split("\n")
            section_title = lines[0].strip()
            section_body = "\n".join(lines[1:]).strip()

            # Extract any bash commands inside fenced code blocks
            commands = []
            code_blocks = re.findall(r"```(?:bash|sh)?\n(.*?)\n```", section_body, re.DOTALL)
            for block in code_blocks:
                for line in block.strip().split("\n"):
                    clean_line = line.strip()
                    if clean_line and not clean_line.startswith("#"):
                        commands.append(clean_line)

            chunk_id = f"{runbook_name}#{section_title.lower().replace(' ', '_')}"
            full_content = f"{doc_title} - {section_title}:\n{section_body}"

            chunks.append(
                RunbookChunk(
                    chunk_id=chunk_id,
                    runbook_name=runbook_name,
                    section_title=section_title,
                    content=full_content,
                    diagnostic_commands=commands,
                )
            )

        return chunks

    def search(
        self,
        query: str,
        top_k: int = 3,
        min_score: float = 0.05,
    ) -> list[tuple[RunbookChunk, float]]:
        """Retrieve most relevant runbook chunks for a given incident query.

        Args:
            query: Incident query string containing symptoms, service name, and error tokens.
            top_k: Maximum number of chunks to return.
            min_score: Minimum cosine similarity threshold.

        Returns:
            List of (RunbookChunk, score) tuples sorted in descending order of relevance.
        """
        if not self.is_indexed or self.vectorizer is None or self.tfidf_matrix is None:
            return []

        query_vec = self.vectorizer.transform([query])
        scores = cosine_similarity(query_vec, self.tfidf_matrix)[0]

        top_indices = np.argsort(scores)[::-1]
        results = []

        for idx in top_indices:
            score = float(scores[idx])
            if score < min_score:
                break
            results.append((self.chunks[idx], score))
            if len(results) >= top_k:
                break

        return results
