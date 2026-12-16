import math

import pytest

from algorithms import astar, dijkstra
from algorithms.heuristics import haversine_km, heuristic
from algorithms.weights import edge_weight
from services.routing_context import build_routing_context


CRITERIA = ("distance", "time", "elevation", "difficulty")


def node(key, longitude):
    return {"id": key, "lat": 0.0, "lng": longitude}


def arc(start, end, distance, **attributes):
    return {"from": start, "to": end, "distance_km": distance,
            "oneway:foot": "yes", **attributes}


@pytest.fixture
def rounded_graph():
    nodes = [node("A", 0), node("B", 0.00045), node("T", 0.0009)]
    edges = [arc("A", "B", 0.05), arc("B", "T", 0.05),
             arc("A", "T", 0.10002), arc("T", "A", 0, closed="yes")]
    return nodes, edges


def estimate(context, current, goal, criterion):
    return heuristic(current, goal, context.astar_vectors, criterion, context.astar_scales)


def path_cost(context, path, criterion):
    return sum(
        edge_weight(next(arc["edge"] for arc in context.graph[u] if arc["node"] == v), criterion)
        for u, v in zip(path, path[1:])
    )


def simple_paths(edges, path, goal):
    """Enumerate this fixture's directed paths independently of the search queues."""
    if path[-1] == goal:
        yield path
        return
    for edge in edges:
        if edge["from"] == path[-1] and edge["to"] not in path and "closed" not in edge:
            yield from simple_paths(edges, [*path, edge["to"]], goal)


@pytest.mark.parametrize("criterion,scale", [("distance", 1), ("time", 12)])
def test_rounded_edge_and_early_exit_counterexample(rounded_graph, criterion, scale):
    nodes, edges = rounded_graph
    context = build_routing_context(nodes, edges)
    remaining = edge_weight(edges[1], criterion)
    old_estimate = scale * haversine_km(nodes[1], nodes[2])
    direct = edge_weight(edges[2], criterion)
    first = edge_weight(edges[0], criterion)
    assert remaining < old_estimate
    assert first + remaining < direct < first + old_estimate
    assert 0 < estimate(context, "B", "T", criterion) <= remaining


@pytest.mark.parametrize("criterion", CRITERIA)
@pytest.mark.parametrize("with_context", [False, True])
def test_optimum_and_unreachable_reverse(rounded_graph, criterion, with_context):
    nodes, edges = rounded_graph
    context = build_routing_context(nodes, edges)
    options = {"routing_context": context} if with_context else {}
    source_edges = {(e["from"], e["to"]): e for e in edges}
    expected = min(
        sum(edge_weight(source_edges[u, v], criterion) for u, v in zip(path, path[1:]))
        for path in simple_paths(edges, ["A"], "T")
    )
    for algorithm in (astar, dijkstra):
        result = algorithm.calculate_route(nodes, edges, "A", "T", criterion, **options)
        assert path_cost(context, result["path"], criterion) == expected
        assert algorithm.calculate_route(nodes, edges, "T", "A", criterion, **options) is None


@pytest.mark.parametrize("criterion", CRITERIA)
def test_consistency_for_all_arcs_and_goals(rounded_graph, criterion):
    nodes, edges = rounded_graph
    context = build_routing_context(nodes, edges)
    for goal in context.graph:
        assert estimate(context, goal, goal, criterion) == 0
        for source, neighbors in context.graph.items():
            h = estimate(context, source, goal, criterion)
            assert h >= 0
            if criterion in {"elevation", "difficulty"}:
                assert h == 0
            for entry in neighbors:
                weight = edge_weight(entry["edge"], criterion)
                assert h <= weight + estimate(context, entry["node"], goal, criterion)


@pytest.mark.parametrize("bad_node", [None, {"id": "B"}, node("B", math.nan), node("B", 181)])
def test_invalid_coordinates_disable_geography_for_the_entire_graph(bad_node):
    nodes = [node("A", 0), node("T", 1)]
    if bad_node is not None:
        nodes.append(bad_node)
    edges = [arc("A", "B", 0.01), arc("B", "T", 0.01), arc("A", "T", 0.03)]
    context = build_routing_context(nodes, edges)
    assert context.astar_scales == {"distance": 0, "time": 0}
    for prepared in (None, context):
        route = astar.calculate_route(nodes, edges, "A", "T", "distance", routing_context=prepared)
        assert path_cost(context, route["path"], "distance") == 0.02


def test_zero_cost_with_positive_separation_only_disables_affected_criterion():
    nodes = [node("A", 0), node("B", 0.001), node("T", 0.002)]
    edges = [arc("A", "B", 0, elevation_gain_m=10), arc("B", "T", 0.12)]
    context = build_routing_context(nodes, edges)
    assert context.astar_scales["distance"] == 0
    assert 0 < context.astar_scales["time"] <= 12


def test_coincident_and_antipodal_coordinates():
    nodes = [node("A", 180), node("B", -180), node("T", 0)]
    edges = [arc("A", "B", 0), arc("B", "T", 20016)]
    context = build_routing_context(nodes, edges)
    assert estimate(context, "A", "T", "distance") == estimate(context, "B", "T", "distance")
    assert 0 < estimate(context, "B", "T", "distance") <= 20016
