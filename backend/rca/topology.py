"""Microservice topology and dependency graph for AEGIS Root Cause Analysis."""

import networkx as nx

BOUTIQUE_SERVICES = [
    "frontend",
    "cartservice",
    "productcatalogservice",
    "currencyservice",
    "paymentservice",
    "shippingservice",
    "emailservice",
    "checkoutservice",
    "recommendationservice",
    "adservice",
    "loadgenerator",
]

# Static call dependencies in Google Online Boutique: (caller -> callee)
BOUTIQUE_CALL_EDGES: list[tuple[str, str]] = [
    ("loadgenerator", "frontend"),
    # Frontend dependencies
    ("frontend", "checkoutservice"),
    ("frontend", "cartservice"),
    ("frontend", "productcatalogservice"),
    ("frontend", "currencyservice"),
    ("frontend", "recommendationservice"),
    ("frontend", "shippingservice"),
    ("frontend", "adservice"),
    # Checkout dependencies
    ("checkoutservice", "cartservice"),
    ("checkoutservice", "productcatalogservice"),
    ("checkoutservice", "currencyservice"),
    ("checkoutservice", "paymentservice"),
    ("checkoutservice", "shippingservice"),
    ("checkoutservice", "emailservice"),
    # Recommendation dependencies
    ("recommendationservice", "productcatalogservice"),
]


def build_boutique_dependency_graph() -> nx.DiGraph:
    """Build directed service call dependency graph for Google Online Boutique.

    An edge (u, v) denotes that service `u` makes RPC/HTTP requests to service `v`.
    When service `v` degrades, errors and latency propagate upstream towards `u`.

    Returns:
        networkx.DiGraph with service nodes and call edges.
    """
    g = nx.DiGraph()

    for svc in BOUTIQUE_SERVICES:
        g.add_node(svc, service=svc)

    for caller, callee in BOUTIQUE_CALL_EDGES:
        g.add_edge(caller, callee, weight=1.0)

    return g


def get_reversed_dependency_graph(g: nx.DiGraph | None = None) -> nx.DiGraph:
    """Return the reversed dependency graph where edges point from callee to caller.

    Useful for tracing the forward direction of failure propagation (cause -> symptom).
    """
    graph = g or build_boutique_dependency_graph()
    return graph.reverse(copy=True)
