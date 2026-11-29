"""LLM Incident Copilot and Runbook RAG package for AEGIS (ADR-001).

Ingests SRE runbooks, performs semantic cosine retrieval, generates executive incident
briefs with source citations, and provides interactive grounded operator Q&A.
"""

from backend.copilot.chat import CopilotChatEngine
from backend.copilot.rag import RunbookChunk, RunbookIndex
from backend.copilot.summarizer import (
    IncidentBrief,
    IncidentContext,
    IncidentSummarizer,
)

__all__ = [
    "RunbookChunk",
    "RunbookIndex",
    "IncidentContext",
    "IncidentBrief",
    "IncidentSummarizer",
    "CopilotChatEngine",
]
