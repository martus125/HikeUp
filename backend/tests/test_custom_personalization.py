import json
from unittest.mock import MagicMock, patch

import pytest

import database
from algorithms import astar, custom, dijkstra, greedy
from algorithms.weights import custom_hikeup_edge_weight
from models.experience_config import apply_shelter_preference, get_all_levels, get_limits
from services.routing_context import build_routing_context
from test_auth import auth_app, sign_in  # noqa: F401
from validation import ValidationError, profile_data


PROFILES = {
    "beginner": (15, 40, 2, 400, 500, 200),
    "intermediate": (25, 65, 4, 800, 1000, 350),
    "advanced": (35, 100, 6, 1500, 2000, 500),
}


@pytest.mark.parametrize("level,expected", PROFILES.items())
def test_profiles_are_independent_and_accepted(level, expected):
    profile = get_limits(level)
    keys = ("max_slope_percent", "absolute_max_slope_percent", "max_difficulty",
            "max_elevation_gain_m", "max_consecutive_steep", "preferred_elevation_per_hour")
    assert tuple(profile[key] for key in keys) == expected
    assert profile_data({"experience_level": level})[0] == level


def test_only_current_profiles_are_selectable():
    assert get_all_levels() == list(PROFILES)
    for level in ("expert", "senior"):
        with pytest.raises(ValidationError):
            profile_data({"experience_level": level})


@pytest.mark.parametrize("key,value", [
    ("max_distance_km", -1), ("max_distance_km", 1001), ("max_distance_km", float("nan")),
    ("max_distance_km", float("inf")), ("max_distance_km", True), ("max_distance_km", "1.5"),
    ("max_time_min", 0.5), ("max_time_min", 14401), ("max_time_min", None),
    ("max_elevation_loss_m", -1), ("max_elevation_loss_m", 10001),
    ("max_elevation_gain_m", 0), ("absolute_max_slope_percent", 101), ("max_difficulty", 0),
])
def test_invalid_individual_values(key, value):
    with pytest.raises(ValidationError):
        profile_data({"custom_limits": {key: value}})


def test_optional_limits_distinguish_zero_and_missing():
    assert profile_data({})[-1] is None
    assert profile_data({"custom_limits": {}})[-1] == {}
    values = {"max_time_min": 0, "max_distance_km": 0.125, "max_elevation_loss_m": 0}
    assert profile_data({"custom_limits": values})[-1] == values
    assert profile_data({"custom_limits": {"max_distance_km": 0}})[-1] == {"max_distance_km": 0}
    maximums = {"max_distance_km": 1000, "max_time_min": 14400, "max_elevation_loss_m": 10000,
                "max_elevation_gain_m": 10000, "max_difficulty": 6, "absolute_max_slope_percent": 100}
    assert profile_data({"custom_limits": maximums})[-1] == maximums


def node(key, lat=49):
    return {"id": key, "name": key, "lat": lat, "lng": 19}


def edge(a, b, d, *, gain=0, loss=0, difficulty=1, slope=0):
    return {"from": a, "to": b, "distance_km": d, "elevation_gain_m": gain,
            "elevation_loss_m": loss, "difficulty": difficulty, "difficulty_known": True,
            "slope_percent": slope, "oneway:foot": "yes", "access_tags_known": True}


def context(edges, shelters=()):
    nodes = [node(key, 49 + i * 0.0001)
             for i, key in enumerate(sorted({e[key] for e in edges for key in ("from", "to")}))]
    points = [*nodes, *shelters]
    return build_routing_context(nodes, edges, points)


def run(ctx, settings=None, *, level="advanced", enabled=True, prefer=False, baseline=None, criterion="distance"):
    limits = apply_shelter_preference(get_limits(level, settings), prefer)
    return custom.calculate_route(
        ctx.nodes, ctx.edges, "A", "T", criterion, user_limits=limits,
        routing_context=ctx, points=ctx.points, baseline_route=baseline, personalization_enabled=enabled,
    )


def test_advanced_does_not_reward_difficulty_and_profile_pace_is_internal():
    easy = edge("A", "T", 1, gain=150, difficulty=2, slope=15)
    hard = {**easy, "difficulty": 5, "slope_percent": 30}
    advanced = get_limits("advanced")
    assert custom_hikeup_edge_weight(hard, "distance", advanced) > custom_hikeup_edge_weight(
        easy, "distance", advanced,
    )
    slower = {**advanced, "preferred_elevation_per_hour": 200}
    assert custom_hikeup_edge_weight(easy, "distance", slower) > custom_hikeup_edge_weight(
        easy, "distance", advanced,
    )
    ctx = context([easy])
    assert run(ctx, level="beginner")["totals"] == run(ctx)["totals"]


@pytest.mark.parametrize("key,limit,actual,attr", [
    ("max_distance_km", 0.999, 1, None),
    ("max_time_min", 11, 12, None),
    ("max_elevation_loss_m", 2, 3, ("loss", 3)),
    ("max_elevation_gain_m", 2, 3, ("gain", 3)),
    ("absolute_max_slope_percent", 10, 10.001, ("slope", 10.001)),
    ("max_difficulty", 2, 3, ("difficulty", 3)),
])
def test_each_limit_reports_full_precision(key, limit, actual, attr):
    ctx = context([edge("A", "T", 1, **(dict([attr]) if attr else {}))])
    result = run(ctx, {key: limit})
    assert result["recommendation_status"] == "difficult_route"
    check = result["profile_evaluation"]["constraint_checks"][key]
    assert not check["met"] and check["individual"]
    assert (check["limit"], check["actual"], check["excess"]) == pytest.approx((limit, actual, actual-limit))
    assert "wśród analizowanych" in result["message"].lower()


def enumerate_paths(edges, start, end, visited=()):
    if start == end:
        yield ()
        return
    for candidate in edges:
        if candidate["from"] == start and candidate["to"] not in (*visited, start):
            for rest in enumerate_paths(edges, candidate["to"], end, (*visited, start)):
                yield (candidate, *rest)


def test_descent_candidate_matches_independent_feasible_optimum():
    edges = [edge("A", "T", 1, loss=10), edge("A", "B", 0.55), edge("B", "T", 0.55)]
    ctx = context(edges)
    feasible = [sum(e["distance_km"] for e in path) for path in enumerate_paths(edges, "A", "T")
                if sum(e["elevation_loss_m"] for e in path) <= 0
                and sum(e["distance_km"] for e in path) <= 1.2]
    result = run(ctx, {"max_distance_km": 1.2, "max_elevation_loss_m": 0})
    assert result["recommendation_status"] == "recommended"
    assert result["totals"]["distance_km"] == min(feasible)
    assert "profile_constrained_descent" in result["profile_evaluation"]["selected_candidate_sources"]
    assert result["path"] == run(ctx, {"max_distance_km": 1.2, "max_elevation_loss_m": 0})["path"]
    blocked = run(ctx, {"max_distance_km": 0, "max_time_min": 0, "max_elevation_loss_m": 0})
    assert blocked["recommendation_status"] == "difficult_route"
    assert {"max_distance_exceeded", "max_time_exceeded"} <= set(blocked["profile_evaluation"]["violations"])


def shelter(key, node_key):
    return {**node(key), "type": "shelter", "routing_node_id": node_key}


@pytest.mark.parametrize("settings", [{"max_distance_km": 1.02}, {"max_time_min": 12}, {"max_elevation_loss_m": 0}])
def test_shelter_detour_respects_each_new_limit(settings):
    edges = [edge("A", "T", 1), edge("A", "H", 0.5), edge("H", "T", 0.55, loss=3)]
    ctx = context(edges, [shelter("hut", "H"), shelter("hut2", "T")])
    # Both POIs are nearby, but only H requires a detour.
    restricted = run(ctx, settings, prefer=True)
    assert restricted["path"] == ["A", "T"]
    assert restricted["totals"]["shelters_count"] == 2
    assert [s["id"] for s in restricted["profile_evaluation"]["visited_shelters"]] == ["hut2"]
    assert any("individual_limits" in r["reasons"]
               for r in restricted["profile_evaluation"]["shelter_rejected_variants"])
    assert not run(ctx, settings)["profile_evaluation"]["shelter_preference_enabled"]


def test_baseline_requires_matching_criterion_endpoints_and_context():
    ctx = context([edge("A", "T", 1), edge("A", "B", 2), edge("B", "T", 2)])
    base = dijkstra.calculate_route(ctx.nodes, ctx.edges, "A", "T", "distance", routing_context=ctx)
    assert run(ctx, enabled=False, baseline={**base, "_routing_context": ctx})["metrics"]["baseline_reused"]
    invalid = [{"criterion": "time"}, {"path": ["A", "B"]}, {"_routing_context": None}]
    for changes in invalid:
        supplied = {**base, "_routing_context": ctx, "totals": {"distance_km": 99}, **changes}
        result = run(ctx, {"max_distance_km": 0}, enabled=False, prefer=True, baseline=supplied)
        assert result["path"] == ["A", "T"]
        assert result["totals"]["distance_km"] == 1
        assert not result["metrics"]["baseline_reused"]


def test_route_contract_off_and_unreachable_for_all_algorithms():
    ctx = context([edge("A", "T", 1)])
    for algorithm in (dijkstra, astar, greedy, custom):
        args = (ctx.nodes, ctx.edges)
        assert algorithm.calculate_route(*args, "T", "A", routing_context=ctx) is None
        assert algorithm.calculate_route(*args, "A", "T", routing_context=ctx)["path"] == ["A", "T"]


@pytest.mark.parametrize("legacy,current", [("expert", "advanced"), ("senior", "beginner")])
def test_saved_settings_round_trip_and_clear_with_isolated_sql_cursor(auth_app, legacy, current):
    client = auth_app[0].test_client()
    headers = {"X-CSRF-Token": sign_in(client)}
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    stored = {}

    def execute(query, parameters):
        if "INSERT INTO user_profiles" in query:
            assert "age_years" not in query and "route_preference" not in query
            uid, level, shelters, values = parameters
            _, age, _, preference, _, previous_limits = stored[uid]
            limits = json.loads(values.dumps(values.adapted)) if values is not None else previous_limits
            stored[uid] = (uid, age, level, preference, shelters, limits)
        elif "FROM user_profiles" in query:
            uid, _, level, _, shelters, limits = stored[parameters[0]]
            cursor.fetchone.return_value = (uid, level, shelters, limits)

    cursor.execute.side_effect = execute
    settings = {"max_distance_km": 1.25, "max_time_min": 0, "max_elevation_loss_m": 100,
                "max_elevation_gain_m": 250, "absolute_max_slope_percent": 30, "max_difficulty": 2}
    stored[7] = (7, 30, legacy, "distance", True, settings)
    with patch.object(database, "get_connection", return_value=connection):
        profile = client.get("/api/profile").json
        assert profile["experience_level"] == current
        assert "age_years" not in profile and "route_preference" not in profile
        assert profile["custom_limits"] == settings
        assert stored[7][2] == legacy
        assert all(get_limits(current, settings)[key] == value for key, value in settings.items())
        remaining = {key: value for key, value in settings.items() if key != "max_difficulty"}
        for limits in (None, settings, remaining, {}):
            payload = {"experience_level": "intermediate", "prefer_shelters": True}
            if limits is not None:
                payload["custom_limits"] = limits
            assert client.put("/api/profile", json=payload, headers=headers).status_code == 200
            profile = client.get("/api/profile").json
            assert profile["experience_level"] == "intermediate"
            assert (stored[7][1], stored[7][3]) == (30, "distance")
            assert profile["custom_limits"] == (settings if limits is None else limits)
            resolved = get_limits(profile["experience_level"], profile["custom_limits"])
            assert resolved["max_difficulty"] == (2 if limits in (None, settings) else 4)


def test_whole_itinerary_limits_shelter_lists_and_explicit_opt_out(auth_app):
    client = auth_app[0].test_client()
    headers = {"X-CSRF-Token": sign_in(client)}
    ctx = context([edge("A", "B", 0.6), edge("B", "T", 0.6)],
                  [shelter("hut", "B"), {**shelter("near", "X"), "lat": 49.002}])
    profile = {"experience_level": "advanced", "prefer_shelters": True, "route_preference": "distance",
               "custom_limits": {"max_distance_km": 1, "max_time_min": 12}}
    data = {"start": "A", "end": "T", "waypoints": ["B"], "algorithm": "custom_hikeup"}
    with patch("routes.map_routes.load_routing_context", return_value=ctx), patch.object(
        database, "get_user_profile", return_value=profile,
    ) as load:
        response = client.post("/api/route", json=data, headers=headers)
        assert response.status_code == 200
        result = response.json["routes"][0]
        assert result["recommendation_status"] == "difficult_route"
        assert {item["id"] for item in result["nearby_shelters"]} == {"hut", "near"}
        assert {item["id"] for item in result["visited_shelters"]} == {"hut"}
        assert not result["profile_evaluation"]["shelter_preference_matched"]
        assert {c for c in result["profile_evaluation"]["safety_violations"]} == {
            "max_distance_exceeded", "max_time_exceeded",
        }
        response = client.post("/api/route", json={**data, "personalization_enabled": False}, headers=headers)
        assert response.status_code == 200
        assert response.json["criterion"] == "time"
        assert response.json["routes"][0]["recommendation_status"] == "unpersonalized"
        assert load.call_count == 1
        assert client.post("/api/route", json={**data, "personalization_enabled": "false"},
                           headers=headers).status_code == 400


@pytest.mark.parametrize("sac,known,status", [
    (2, True, "met"),
    (5, True, "exceeded"),
    (2, False, "unverified"),
])
def test_sac_provenance_cost_and_limit(sac, known, status, monkeypatch):
    from algorithms import weights

    monkeypatch.setattr(weights, "UNKNOWN_SAC_COST", 6)
    segment = {**edge("A", "T", 1, difficulty=sac), "difficulty_known": known}
    result = run(context([segment]), {"max_difficulty": 2})
    evaluation = result["profile_evaluation"]
    check = evaluation["constraint_checks"]["max_difficulty"]
    assert check["status"] == status
    assert check["met"] is (None if not known else sac <= 2)
    assert result["raw_totals"]["max_known_sac"] == (sac if known else None)
    assert weights.edge_weight(segment, "difficulty") == 100 * (sac if known else 6) + 22

    unknown = {**segment, "difficulty_known": False}
    fallback = run(context([unknown]), {"max_difficulty": 2})
    assert fallback["recommendation_status"] == "unverified_route"
    assert fallback["profile_evaluation"]["within_safety_limits"] is False
    assert not fallback["profile_evaluation"]["safety_violations"]
    assert fallback["profile_evaluation"]["selection_safety_violations"] == ["max_difficulty_exceeded"]
    assert fallback["profile_evaluation"]["profile_match_score"] <= evaluation["profile_match_score"]
    assert custom_hikeup_edge_weight(unknown) >= custom_hikeup_edge_weight(segment)


def test_steep_descent_counts_toward_individual_time_limit():
    result = run(context([edge("A", "T", 1, loss=300, slope=30)]),
                 {"max_time_min": 20}, criterion="time")
    assert result["raw_totals"]["route_weight"] == result["raw_totals"]["time_min"] == 22
    assert result["profile_evaluation"]["constraint_checks"]["max_time_min"]["excess"] == 2
