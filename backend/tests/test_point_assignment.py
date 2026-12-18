"""Points must be mapped to the main trail network, never to cut-off fragments."""
from algorithms.common import build_graph, main_network_node_ids
from data_pipeline.assign_points import assign_points
from data_pipeline.validate_routing_data import analyze_data

# Main network A-B-C; X is a cut-off node 10 m from the point, B is 50 m away.
NODES = [
    {"id": "A", "lat": 49.0, "lng": 19.0},
    {"id": "B", "lat": 49.00045, "lng": 19.0},
    {"id": "C", "lat": 49.0009, "lng": 19.0},
    {"id": "X", "lat": 49.00045, "lng": 19.00055},
    {"id": "Y", "lat": 49.00045, "lng": 19.0006},
]
EDGES = [
    {"from": "A", "to": "B", "distance_km": 0.05},
    {"from": "B", "to": "C", "distance_km": 0.05},
    {"from": "X", "to": "Y", "distance_km": 0.01, "foot": "no"},
]


def test_main_network_skips_isolated_nodes():
    assert main_network_node_ids(build_graph(EDGES)) == {"A", "B", "C"}


def test_point_is_assigned_to_main_network_not_nearest_isolated_node():
    point = {"name": "Schronisko", "lat": 49.00045, "lng": 19.00068}
    unreachable = assign_points([point], NODES, EDGES)
    assert unreachable == []
    assert point["nearest_routing_node_id"] == "B"
    assert 45 < point["distance_to_trail_m"] < 55


def test_point_far_from_network_is_hidden():
    point = {"name": "Szczyt bez szlaku", "lat": 49.01, "lng": 19.0}
    assert assign_points([point], NODES, EDGES) == [("Szczyt bez szlaku", point["distance_to_trail_m"])]
    assert point["nearest_routing_node_id"] is None


def test_validation_reports_points_outside_main_network():
    points = {"nodes": [{"name": "OK", "nearest_routing_node_id": "B"},
                        {"name": "Odcięty", "nearest_routing_node_id": "X"},
                        {"name": "Ukryty", "nearest_routing_node_id": None}]}
    report = analyze_data({"nodes": NODES, "edges": EDGES}, points)
    assert report["poi"]["outside_main_network"] == ["Odcięty"]
    assert report["poi"]["hidden_off_network"] == 1
    assert any("Odcięty" in blocker for blocker in report["blockers"])
