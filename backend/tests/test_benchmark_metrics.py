from unittest.mock import patch

import pytest

from algorithms import astar, custom, dijkstra, greedy
from algorithms.common import SearchMetrics
from algorithms.weights import edge_weight
from models.experience_config import apply_shelter_preference, get_limits
from services.routing_context import build_routing_context
from test_auth import auth_app  # noqa: F401


def arc(start, end, distance, **attributes):
    return {"from": start, "to": end, "distance_km": distance,
            "oneway:foot": "yes", **attributes}


def graph(edges, shelters=()):
    keys = sorted({e[key] for e in edges for key in ("from", "to")})
    nodes = [{"id": key, "name": key, "lat": 49, "lng": 19 + i * 0.0001}
             for i, key in enumerate(keys)]
    points = [*nodes, *({"id": "hut-" + node["id"], "name": node["name"], "type": "shelter",
                        "lat": node["lat"], "lng": node["lng"], "routing_node_id": node["id"]}
                       for node in nodes if node["id"] in shelters)]
    return build_routing_context(nodes, edges, points)


def run(module, ctx, start, end, **kwargs):
    return module.calculate_route(ctx.nodes, ctx.edges, start, end, "distance",
                                  points=ctx.points, routing_context=ctx, **kwargs)


@pytest.mark.parametrize("module,options", [(dijkstra, {}), (astar, {}), (greedy, {}),
                                           (custom, {"personalization_enabled": False})])
def test_directed_chain_queue_operations_and_failure_collector(module, options):
    ctx = graph([arc("A", "B", 1), arc("B", "T", 1)])
    for source, target, expected in (("A", "T", (3, 2, 3)), ("A", "A", (1, 0, 1)),
                                     ("T", "A", (1, 0, 1)), ("X", "A", (0, 0, 0))):
        metrics = SearchMetrics()
        result = run(module, ctx, source, target, metrics=metrics, **options)
        assert (metrics.visited_nodes, metrics.analyzed_edges, metrics.queue_pushes) == expected
        assert metrics.route_selection_time_ns >= metrics.search_time_ns >= 0
        if source in {"T", "X"}:
            assert result is None
            assert metrics.result_totals_time_ns == 0
        else:
            assert result["metrics"]["route_selection_time_ns"] == metrics.route_selection_time_ns


@pytest.mark.parametrize("module,options", [(dijkstra, {}), (astar, {}),
                                           (custom, {"personalization_enabled": False})])
def test_stale_entry_is_not_a_visit(module, options):
    ctx = graph([arc("A", "X", 4), arc("A", "Y", 1), arc("Y", "X", 1), arc("X", "T", 10)])
    result = run(module, ctx, "A", "T", **options)
    stats = result["metrics"]
    assert (stats["visited_nodes"], stats["analyzed_edges"], stats["queue_pushes"]) == (4, 4, 5)


def test_astar_counts_real_reexpansion(monkeypatch):
    ctx = graph([arc("A", "X", 4), arc("A", "Y", 1), arc("Y", "X", 1), arc("X", "T", 10)])
    # Force an admissible but inconsistent estimate to exercise the reopening path.
    monkeypatch.setattr(astar, "heuristic", lambda node, *_: 5 if node == "Y" else 0)
    result = run(astar, ctx, "A", "T")
    stats = result["metrics"]
    assert (stats["visited_nodes"], stats["analyzed_edges"], stats["queue_pushes"]) == (5, 5, 6)
    assert result["raw_totals"]["route_weight"] == 12


def test_custom_counts_failed_search_and_rejected_shelter_candidate():
    ctx = graph([arc("A", "T", 1, difficulty_known=True), arc("H", "T", 0.5, difficulty_known=True),
                 arc("A", "J", 0.6, difficulty_known=True), arc("J", "T", 0.6, difficulty_known=True)], shelters=("H", "J"))
    limits = apply_shelter_preference(get_limits("intermediate"), True)
    result = run(custom, ctx, "A", "T", user_limits=limits)
    metrics = result["metrics"]
    # 6 searches for the standard candidates, one search from A to both shelters
    # (H is unreachable, so it counts as failed) and J -> T. H gets no second leg.
    assert metrics["internal_searches"] == 8
    assert metrics["internal_searches_succeeded"] == 7
    assert metrics["internal_searches_failed"] == 1
    assert metrics["shelter_attempts"] == 2
    assert (metrics["candidates_generated"], metrics["candidates_unique"],
            metrics["candidates_eligible"]) == (7, 2, 1)
    assert result["profile_evaluation"]["shelter_rejected_variants"]
    assert result["path"] == ["A", "T"]


def test_custom_counts_edges_rejected_by_local_filter():
    ctx = graph([arc("A", "T", 1, difficulty=6, difficulty_known=True)])
    result = run(custom, ctx, "A", "T", user_limits=get_limits("beginner"))
    stats = result["metrics"]
    assert stats["internal_searches_failed"] == 4
    assert stats["analyzed_edges"] == 6
    assert stats["visited_nodes"] == 8
    assert stats["queue_pushes"] == 8


def test_custom_baseline_accounting_and_diagnostics_do_not_change_route():
    ctx = graph([arc("A", "T", 1)])
    reference = run(dijkstra, ctx, "A", "T")
    baseline = {**reference, "_routing_context": ctx}
    for enabled in (False, True):
        a = run(custom, ctx, "A", "T", personalization_enabled=enabled)
        collector = SearchMetrics()
        b = run(custom, ctx, "A", "T", personalization_enabled=enabled, baseline_route=baseline,
                metrics=collector)
        am, bm = a["metrics"], b["metrics"]
        assert a["path"] == b["path"] == reference["path"]
        assert a["raw_totals"] == b["raw_totals"] == reference["raw_totals"]
        assert not am["baseline_reused"] and bm["baseline_reused"]
        assert am["internal_searches"] == bm["internal_searches"] + 1
        assert am["visited_nodes"] == bm["visited_nodes"] + reference["metrics"]["visited_nodes"]
        assert bm["baseline_search_time_ns"] == reference["metrics"]["route_selection_time_ns"]
        assert bm["additional_selection_time_ns"] == bm["route_selection_time_ns"]
        assert am["additional_selection_time_ns"] + am["baseline_search_time_ns"] == am["route_selection_time_ns"]


@pytest.mark.parametrize("module", [dijkstra, astar, greedy, custom])
def test_raw_directional_totals_and_opt_in_collector(module):
    ctx = graph([arc("T", "A", 0.12567, **{"oneway:foot": "no"}, elevation_gain_m=3.12,
                     elevation_loss_m=7.349, slope_percent=3.456, difficulty=2)])
    reference = run(module, ctx, "A", "T")
    actual = run(module, ctx, "A", "T", metrics=SearchMetrics())
    raw = actual["raw_totals"]
    assert raw == reference["raw_totals"]
    assert actual["path"] == reference["path"]
    assert raw["distance_km"] == 0.12567
    assert actual["totals"]["distance_km"] == 0.13
    assert raw["elevation_gain_m"] == 7.349
    assert raw["elevation_loss_m"] == 3.12
    assert raw["max_slope_percent"] == pytest.approx(3.456)
    assert raw["average_slope_percent"] == pytest.approx(3.456)
    assert raw["route_weight"] == edge_weight(ctx.graph["A"][0].edge, "distance")
    assert raw["unknown_difficulty_percent"] == 100


def test_unknown_difficulty_share_is_available_before_presentation_rounding():
    ctx = graph([arc("A", "B", 0.1, difficulty_known=True), arc("B", "T", 0.2)])
    result = run(dijkstra, ctx, "A", "T")
    assert result["raw_totals"]["unknown_difficulty_percent"] == pytest.approx(200 / 3)
    assert result["totals"]["unknown_difficulty_percent"] == 66.7


def test_production_api_multi_leg_preserves_baseline_accounting(auth_app):
    ctx = graph([arc("A", "B", 0.1234), arc("B", "T", 0.1344)])
    client = auth_app[0].test_client()
    with patch("routes.map_routes.load_routing_context", return_value=ctx):
        response = client.post("/api/route", json={
            "start": "A", "end": "T", "waypoints": ["B"], "criterion": "distance",
        })
    assert response.status_code == 200
    by_algorithm = {route["algorithm"]: route for route in response.json["routes"]}
    d, c = by_algorithm["dijkstra"], by_algorithm["custom_hikeup"]
    assert c["metrics"]["baseline_reused_by_leg"] == [True, True]
    assert c["metrics"]["internal_searches"] == 0
    assert c["metrics"]["baseline_search_time_ns"] == d["metrics"]["route_selection_time_ns"]
    assert c["metrics"]["route_selection_time_ns"] == c["metrics"]["additional_selection_time_ns"]
    assert c["raw_totals"]["route_weight"] == pytest.approx(0.2578)
    assert c["api_response_preparation_time_ns"] >= 0
