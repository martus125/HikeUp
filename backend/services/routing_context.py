"""Współdzielone, niemodyfikowane indeksy grafu routingu.

Kontekst jest budowany raz na proces backendu i przekazywany wszystkim
algorytmom. Nie przechowuje wyników tras ani danych profilu użytkownika.
"""

from dataclasses import dataclass
from functools import lru_cache

from algorithms.common import (
    build_edge_map,
    build_graph,
)
from algorithms.custom import map_shelters
from algorithms.heuristics import prepare_astar_heuristic
from services.map_service import normalize_collection, load_full_map, load_points


@dataclass(frozen=True, slots=True)
class RoutingContext:
    """Indeksy mapy współdzielone przez wyszukiwania w jednym procesie."""

    nodes: list
    edges: list
    points: list
    graph: dict
    nodes_by_id: dict
    edges_by_nodes: dict
    node_ids: frozenset
    points_by_id: dict
    astar_vectors: dict
    astar_scales: dict
    shelters: tuple


def build_routing_context(nodes, edges, points=None):
    """Buduje kontekst z przekazanych kolekcji bez kopiowania ich zawartości."""
    points = normalize_collection(points or [])
    nodes_by_id = {
        node.get("id"): node
        for node in nodes
        if isinstance(node, dict) and node.get("id") is not None
    }
    points_by_id = {
        point.get("id"): point
        for point in points
        if isinstance(point, dict) and point.get("id") is not None
    }

    graph = build_graph(edges)
    astar_vectors, astar_scales = prepare_astar_heuristic(graph, nodes_by_id)

    return RoutingContext(
        nodes=nodes,
        edges=edges,
        points=points,
        graph=graph,
        nodes_by_id=nodes_by_id,
        edges_by_nodes=build_edge_map(edges),
        node_ids=frozenset(nodes_by_id),
        points_by_id=points_by_id,
        astar_vectors=astar_vectors,
        astar_scales=astar_scales,
        shelters=tuple(map_shelters(nodes_by_id, points)),
    )


@lru_cache(maxsize=1)
def load_routing_context():
    """Ładuje i indeksuje mapę tylko raz na proces uruchomionego backendu."""
    full_map = load_full_map()
    return build_routing_context(
        full_map["nodes"],
        full_map["edges"],
        load_points(),
    )


def routing_context_is_cached():
    """Informuje, czy bieżący proces ma już przygotowany kontekst."""
    return load_routing_context.cache_info().currsize > 0
