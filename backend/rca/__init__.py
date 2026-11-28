"""Root Cause Analysis (RCA) package for AEGIS.

Implements Personalized PageRank over microservice dependency graphs,
anomaly prior weight fusion from Forecaster and Log Anomaly detectors,
and RCAEval benchmark metrics.
"""

from backend.rca.engine import RCAResult, RootCauseAnalysisEngine
from backend.rca.eval import RCAEvalReport, RCAEvaluator
from backend.rca.pagerank import PersonalizedPageRankLocator
from backend.rca.topology import (
    BOUTIQUE_CALL_EDGES,
    BOUTIQUE_SERVICES,
    build_boutique_dependency_graph,
    get_reversed_dependency_graph,
)

__all__ = [
    "BOUTIQUE_SERVICES",
    "BOUTIQUE_CALL_EDGES",
    "build_boutique_dependency_graph",
    "get_reversed_dependency_graph",
    "PersonalizedPageRankLocator",
    "RCAResult",
    "RootCauseAnalysisEngine",
    "RCAEvalReport",
    "RCAEvaluator",
]
