import json
from collections import Counter

import pytest
from shapely import LineString

from compare_geometry import (
    compare_run, differences, endpoint_comparison, geometry_metrics, project_segments,
)
from export_gpx import export_gpx, read_gpx
from generate_maps import generate_maps
from generate_reports import generate_reports, read_table
import run_experiments
from run_route_comparison import route_geometry, run_study
from services.routing_context import build_routing_context
from study import METADATA_FIELDS, SCENARIO_FIELDS, category, load_scenarios, read_json, sha256, write_csv


def scenario(key="sample", **updates):
    return {"scenario_id": key, "start_name": "A", "start_node_id": "a",
            "end_name": "B", "end_node_id": "b", "category": "short",
            "reference_gpx_file": "", "enabled": "true", **updates}


def test_scenario_configuration_and_category_boundaries(tmp_path):
    file = tmp_path / "scenarios.csv"
    write_csv(file, SCENARIO_FIELDS, [scenario(), scenario("disabled", enabled="0")])
    assert [s["enabled"] for s in load_scenarios(file)] == [True, False]


@pytest.fixture
def experiment_context(tmp_path, monkeypatch):
    nodes = [{"id": key, "lat": 49, "lng": lon}
             for key, lon in (("a", 19), ("h", 19.001), ("b", 19.002))]
    points = [{**nodes[1], "id": "hut", "routing_node_id": "h", "type": "shelter"}]
    edges = [
        {"from": "a", "to": "b", "distance_km": 1, "difficulty": 2, "difficulty_known": False},
        {"from": "a", "to": "h", "distance_km": 0.53, "difficulty": 1, "difficulty_known": True},
        {"from": "h", "to": "b", "distance_km": 0.53, "difficulty": 1, "difficulty_known": True},
    ]
    ctx = build_routing_context(nodes, edges, points)
    monkeypatch.setattr(run_experiments, "load_routing_context", lambda: ctx)
    monkeypatch.setattr(run_experiments, "run_provenance", lambda output: (output / "run", {}))
    write_csv(tmp_path / "scenarios.csv", SCENARIO_FIELDS,
              [scenario(), scenario("unknown", end_node_id="missing")])
    return ctx


def test_personalization_matrix_and_paired_limits(tmp_path, monkeypatch, experiment_context):
    original = run_experiments.weights.UNKNOWN_SAC_COST
    seen = []
    generate = run_experiments.generate

    def observe(*args, **kwargs):
        seen.append(run_experiments.weights.UNKNOWN_SAC_COST)
        return generate(*args, **kwargs)

    monkeypatch.setattr(run_experiments, "generate", observe)
    run = run_experiments.run_personalization(
        tmp_path, tmp_path / "personal", "sample", "beginner", {"max_distance_km": 0.9},
    )
    rows = read_table(run / "personalization.csv")
    assert len(rows) == 96
    assert Counter(seen) == {2: 18, 4: 18, 6: 18}
    assert run_experiments.weights.UNKNOWN_SAC_COST == original
    assert set(row["profile"] for row in rows) == {"beginner", "intermediate", "advanced", "individual"}
    off, on = [row for row in rows if row["criterion"] == "distance"
               and row["comparison"] == "q6__individual__shelter_0"]
    checks = [json.loads(row["constraint_checks"]) for row in (off, on)]
    assert all(check["max_distance_km"]["limit"] == 0.9 for check in checks)
    assert checks[0]["max_distance_km"]["excess"] == pytest.approx(0.1)
    assert off["sac_limit_status"] == "unverified"
    assert on["fallback_used"] == "True"
    assert (run / on["gpx_file"]).exists()
    assert any(row["variant"] == "on" and row["prefer_shelters"] == "True"
               and json.loads(row["visited_shelters"]) for row in rows)


def test_performance_schedule_metrics_and_summary(tmp_path, monkeypatch, experiment_context):
    search = run_experiments.search_route
    seen = []

    def observe(ctx, scenario, algorithm, criterion, options):
        seen.append(ctx)
        assert "baseline_route" not in options
        return search(ctx, scenario, algorithm, criterion, options)

    monkeypatch.setattr(run_experiments, "search_route", observe)
    run = run_experiments.run_performance(tmp_path, tmp_path / "timing", None, "intermediate")
    rows = read_table(run / "timings.csv")
    assert len(rows) == 2 * 2 * 5 * 23
    assert all(ctx is experiment_context for ctx in seen)
    measured = [row for row in rows if row["phase"] == "measured" and row["scenario_id"] == "sample"]
    assert set(Counter((row["criterion"], row["algorithm"], row["position"])
                       for row in measured).values()) == {4}
    orders = [run_experiments.balanced_order(i) for i in range(20)]
    adjacent = Counter(pair for order in orders for pair in zip(order, order[1:]))
    assert len(adjacent) == 20 and set(adjacent.values()) == {4}
    assert all(float(row["cost_difference_percent"]) == pytest.approx(0) for row in measured
               if row["algorithm"] in ("astar", "custom_off"))
    assert all(row["baseline_reused"] == "False" for row in measured
               if row["algorithm"].startswith("custom"))
    assert all(int(row["queue_pushes"]) > 0 and int(row["route_selection_time_ns"]) > 0 for row in measured)
    summary = read_table(run / "summary.csv")
    assert len(summary) == 20
    assert all(row["n"] == "20" for row in summary)
    assert all(row["timed_n"] == "0" and not row["median_ns"] for row in summary
               if row["status"] == "unknown_node")


def test_timing_summary_excludes_warmup_and_uses_inclusive_quartiles():
    group = dict.fromkeys(run_experiments.TIMING_GROUP, "sample")
    rows = [{**group, "phase": "measured", "status": "ok", "route_selection_time_ns": time}
            for time in (10, 20, 30, 40, 100)]
    rows.append({**rows[0], "phase": "warmup", "route_selection_time_ns": 2000})
    summary, = run_experiments.timing_summary(rows)
    assert (summary["median_ns"], summary["mean_ns"], summary["min_ns"],
            summary["max_ns"], summary["iqr_ns"]) == (30, 40, 10, 100, 20)
    assert run_experiments.parse_limits(["max_distance_km=8.5", "max_time_min=240"]) == {
        "max_distance_km": 8.5, "max_time_min": 240,
    }
    assert [category(x) for x in (0, 5, 5.0001, 10, 10.1)] == [
        "short", "short", "medium", "medium", "long",
    ]


@pytest.mark.parametrize("changes", [{"scenario_id": "../bad"}, {"enabled": "yes"},
                                     {"category": "bad"}, {"start_node_id": ""}])
def test_invalid_scenario(tmp_path, changes):
    file = tmp_path / "scenarios.csv"
    write_csv(file, SCENARIO_FIELDS, [scenario() | changes])
    with pytest.raises(ValueError):
        load_scenarios(file)


def test_gpx_round_trip_preserves_segments_repeats_and_elevation(tmp_path):
    file = tmp_path / "segments.gpx"
    segments = [[(49, 19, None), (49, 19, None), (49.001, 19.002, 850)],
                [(49.002, 19, 840), (49.003, 19, None)]]
    export_gpx(file, segments, "synthetic")
    assert read_gpx(file) == segments
    assert "<time>" not in file.read_text(encoding="utf-8")
    lines = project_segments(segments)
    stats = geometry_metrics(lines, lines, 50)
    assert len(lines) == 2
    assert stats["hikeup_length_m"] == pytest.approx(sum(line.length for line in lines))


def test_route_gpx_without_elevations(tmp_path):
    file = tmp_path / "route.gpx"
    file.write_text('<gpx version="1.1"><rte><rtept lat="49" lon="19"/>'
                    '<rtept lat="50" lon="20"/></rte></gpx>', encoding="utf-8")
    assert read_gpx(file) == [[(49, 19, None), (50, 20, None)]]


@pytest.mark.parametrize("xml", [
    "", "<html/>", "<gpx>", '<gpx version="1.1"/>',
    '<gpx version="1.1"><rte><rtept lat="91" lon="19"/></rte></gpx>',
    '<gpx version="1.1"><rte><rtept lat="abc" lon="19"/></rte></gpx>',
    '<gpx version="1.1"><rte><rtept lat="49" lon="nan"/></rte></gpx>',
])
def test_invalid_or_empty_gpx(tmp_path, xml):
    file = tmp_path / "bad.gpx"
    file.write_text(xml, encoding="utf-8")
    with pytest.raises(ValueError):
        read_gpx(file)


def test_projection_has_metric_scale_and_correct_axis_order():
    line = project_segments([[(49, 19, None), (49.001, 19, None)]])[0]
    assert line.coords[0][0] == pytest.approx(500000, abs=1e-6)
    assert line.coords[1][0] == pytest.approx(500000, abs=1e-6)
    assert line.length == pytest.approx(111.2, abs=0.2)


@pytest.mark.parametrize("hike,reference,forward,reverse", [
    ([(0, 0), (100, 0)], [(0, 0), (100, 0)], 100, 100),
    ([(0, 20), (100, 20)], [(0, 0), (100, 0)], 0, 0),
    ([(0, 0), (100, 0)], [(0, 0), (50, 0)], 60, 100),
    ([(0, 0), (1, 0), (2, 0), (100, 0)], [(0, 0), (100, 0)], 100, 100),
    ([(0, 0), (100, 0), (0, 0), (100, 0)], [(0, 0), (50, 0)], 60, 100),
])
def test_corridor_has_analytic_forward_and_reverse_values(hike, reference, forward, reverse):
    stats = geometry_metrics([LineString(hike)], [LineString(reference)], 10)
    assert stats["agreement_percent"] == pytest.approx(forward)
    assert stats["reverse_agreement_percent"] == pytest.approx(reverse)
    assert stats["inside_m"] + stats["outside_m"] == pytest.approx(LineString(hike).length)


def test_segments_are_not_joined_with_a_phantom_line():
    pieces = [LineString([(0, 0), (10, 0)]), LineString([(90, 0), (100, 0)])]
    hike = [LineString([(0, 0), (100, 0)])]
    stats = geometry_metrics(hike, pieces, 5)
    assert stats["reference_length_m"] == 20
    assert stats["inside_m"] == pytest.approx(30)
    assert stats["outside_m"] == pytest.approx(70)


def test_zero_length_and_endpoint_review():
    point = (49, 19, None)
    assert geometry_metrics(project_segments([[point, point]]), [], 50)["status"] == "zero_length"
    reference = [[point, (49.001, 19, None)]]
    assert endpoint_comparison(reference, [reference[0][1], point], 50)["endpoint_status"] == "review"
    assert endpoint_comparison(reference, reference[0], 50)["endpoint_status"] == "ok"


def test_signed_absolute_and_relative_differences():
    assert differences(8, 10) == {"signed_difference": -2, "absolute_difference": 2,
                                  "percent_difference": -20, "absolute_percent_difference": 20}
    assert differences(5, 0)["percent_difference"] is None
    assert differences(None, 0) == {}


def test_reverse_edge_uses_full_geometry_and_original_heights():
    nodes = [{"id": "a", "lat": 49, "lng": 19, "elevation": 800},
             {"id": "b", "lat": 49.001, "lng": 19, "elevation": 820}]
    ctx = build_routing_context(nodes, [{"from": "a", "to": "b", "distance_km": 0.125,
                                        "geometry": [[49, 19], [49.0005, 19.0001, 810], [49.001, 19]]}])
    assert route_geometry(ctx, ["b", "a"], "distance", 0.125) == [
        [(49.001, 19, 820), (49.0005, 19.0001, 810), (49, 19, 800)],
    ]


def test_full_pipeline_artifacts_and_failure_accounting(tmp_path, monkeypatch):
    import run_route_comparison

    nodes = [{"id": "a", "lat": 49, "lng": 19},
             {"id": "b", "lat": 49.001, "lng": 19}]
    ctx = build_routing_context(nodes, [{"from": "a", "to": "b", "distance_km": 0.12,
                                        "oneway:foot": "yes"}])
    monkeypatch.setattr(run_route_comparison, "load_routing_context", lambda: ctx)
    write_csv(tmp_path / "scenarios.csv", SCENARIO_FIELDS, [
        scenario() | {"reference_gpx_file": "synthetic.gpx"},
        scenario("unreachable", start_node_id="b", end_node_id="a"),
        scenario("invalid-node", start_node_id="absent"),
    ])
    write_csv(tmp_path / "reference_metadata.csv", METADATA_FIELDS, [
        {"scenario_id": "sample", "source": "synthetic_test", "reference_distance_km": 0.12,
         "reference_time_min": 2, "reference_elevation_gain_m": 0, "reference_elevation_loss_m": 0,
         "reference_max_slope_percent": 7},
    ])
    refs = tmp_path / "reference_gpx"
    refs.mkdir()
    export_gpx(refs / "synthetic.gpx", [[(49, 19, None), (49.001, 19, None)]], "synthetic")
    run = run_study(tmp_path)
    data = read_json(run / "manifest.json")
    assert len(data["execution_order"]) == 24
    assert len(data["commit"]) == 40
    assert data["settings"]["buffers_m"] == [25, 50, 100]
    assert data["settings"]["endpoint_tolerance_m"] == 50
    assert data["settings"]["unknown_sac_cost"] == run_route_comparison.UNKNOWN_SAC_COST
    assert data["settings"]["time_model_version"] == "naismith-langmuir-steep-descent-v1"
    assert data["settings"]["steep_descent_degrees"] == 12
    assert data["settings"]["custom"]["baseline_route_supplied"] is False
    assert data["graph_sha256"] and data["source_sha256"] and data["dependencies"]
    assert data["executed_at"] and isinstance(data["git_dirty"], bool) and data["python"]
    assert data["references"]["sample"]["sha256"] == sha256(refs / "synthetic.gpx")
    routes = read_table(run / "routes.csv")
    assert [r["status"] for r in routes] == ["ok"] * 8 + ["no_route"] * 8 + ["unknown_node"] * 8
    assert len(list((run / "generated_routes").glob("*.gpx"))) == 8
    assert len(list((run / "generated_routes").glob("*.json"))) == 24
    result = read_json(run / routes[0]["json_file"])
    assert result["path"] == ["a", "b"] and result["raw_totals"]["distance_km"] == 0.12
    assert result["time_model_version"] == data["settings"]["time_model_version"]
    assert result["max_known_sac"] is None
    assert float(routes[0]["unknown_difficulty_percent"]) == 100
    assert routes[0]["max_known_sac"] == ""
    assert float(routes[8]["visited_nodes"]) == 1
    assert read_gpx(run / routes[0]["gpx_file"]) == [[(49, 19, None), (49.001, 19, None)]]
    compare_run(run)
    spatial = read_table(run / "spatial_agreement.csv")
    assert len(spatial) == 72
    assert all(float(row["agreement_percent"]) == pytest.approx(100) for row in spatial[:24])
    parameters = read_table(run / "parameter_differences.csv")
    assert parameters[4]["status"] == "method_unverified" and not parameters[4]["signed_difference"]
    assert generate_reports(run) == 10
    assert generate_maps(run) == 8
    for folder in ("maps", "plots"):
        assert all(p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") for p in (run / folder).glob("*.png"))
    assert any(int(row["n"]) for row in read_table(run / "summary.csv"))
    with pytest.raises(FileExistsError):
        compare_run(run)
