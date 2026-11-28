"""Personalized PageRank Root Cause Localization for microservice architectures."""

import networkx as nx

from backend.rca.topology import build_boutique_dependency_graph


class PersonalizedPageRankLocator:
    """Isolates root cause services using Personalized PageRank over dependency graphs."""

    def __init__(
        self,
        graph: nx.DiGraph | None = None,
        alpha: float = 0.85,
        max_iter: int = 100,
        tol: float = 1e-6,
    ) -> None:
        """Initialize PageRank root cause locator.

        Args:
            graph: Base microservice dependency graph (caller -> callee).
            alpha: Damping factor (default 0.85).
            max_iter: Maximum power-iteration steps.
            tol: Convergence tolerance.
        """
        self.base_graph = graph or build_boutique_dependency_graph()
        self.alpha = alpha
        self.max_iter = max_iter
        self.tol = tol

    def locate_root_cause(
        self,
        personalization: dict[str, float],
        edge_weights: dict[tuple[str, str], float] | None = None,
    ) -> list[tuple[str, float]]:
        """Run Personalized PageRank to rank candidate root-cause services.

        Args:
            personalization: Dict mapping service names to anomaly prior weights.
            edge_weights: Optional dict of (u, v) -> weight for dynamic propagation.

        Returns:
            List of (service, score) tuples sorted in descending order of root-cause likelihood.
        """
        g = self.base_graph.copy()

        # Update dynamic edge weights if provided
        if edge_weights:
            for (u, v), w in edge_weights.items():
                if g.has_edge(u, v):
                    g[u][v]["weight"] = max(1e-4, float(w))

        # Ensure all nodes exist in personalization dict
        nodes = list(g.nodes())
        total_weight = sum(personalization.values())

        if total_weight <= 1e-9:
            # Uniform fallback if no priors are present
            norm_p = {node: 1.0 / len(nodes) for node in nodes}
        else:
            norm_p = {node: max(1e-6, personalization.get(node, 0.0)) for node in nodes}
            p_sum = sum(norm_p.values())
            norm_p = {k: v / p_sum for k, v in norm_p.items()}

        try:
            rankings = nx.pagerank(
                g,
                alpha=self.alpha,
                personalization=norm_p,
                max_iter=self.max_iter,
                tol=self.tol,
                weight="weight",
            )
        except nx.PowerIterationFailedConvergence:
            # Fallback to lower damping factor if cyclic graph fails to converge
            rankings = nx.pagerank(
                g,
                alpha=0.50,
                personalization=norm_p,
                max_iter=self.max_iter * 2,
                weight="weight",
            )

        sorted_ranks = sorted(rankings.items(), key=lambda kv: kv[1], reverse=True)
        return sorted_ranks
