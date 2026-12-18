"""Endpointy punktów mapy i wyznaczania tras wszystkimi algorytmami."""
import time

from flask import Blueprint, current_app, jsonify, request

from algorithms.astar import calculate_route as calculate_astar
from algorithms.common import (
    SearchMetrics,
    build_algorithm_result,
    calculate_route_totals,
    list_shelters_near_route,
    round_route_totals,
)
from algorithms.custom import (
    FALLBACK_MESSAGE,
    calculate_route as calculate_custom_hikeup,
    evaluate_route_profile,
    individual_limits_allow_candidate,
    visited_shelters,
)
from algorithms.dijkstra import calculate_route as calculate_dijkstra
from algorithms.greedy import calculate_route as calculate_greedy
from algorithms.weights import validate_criterion
from auth import current_user_id
from models.experience_config import apply_shelter_preference, get_limits
from services.map_service import load_points, resolve_routing_node
from services.routing_context import load_routing_context, routing_context_is_cached
from validation import ValidationError, route_input

map_bp = Blueprint("map", __name__, url_prefix="/api")


ROUTE_ALGORITHMS = [
    {
        "key": "dijkstra",
        "label": "Dijkstra",
        "function": calculate_dijkstra,
    },
    {
        "key": "astar",
        "label": "A*",
        "function": calculate_astar,
    },
    {
        "key": "greedy",
        "label": "Greedy Best-First Search",
        "function": calculate_greedy,
    },
    {
        "key": "custom_hikeup",
        "label": "Custom HikeUp",
        "function": calculate_custom_hikeup,
    },
]


def build_route_points(path_ids, node_lookup, start_point=None, end_point=None):
    """Lista węzłów trasy z nazwami wybranych punktów na początku i końcu."""
    path_points = []

    for node_id in path_ids:
        node = node_lookup.get(node_id)

        if node is None:
            continue

        path_points.append(
            {
                "id": node_id,
                "name": node.get("name", ""),
                "type": node.get("type", "route_node"),
                "lat": node.get("lat"),
                "lng": node.get("lng", node.get("lon")),
                "elevation": node.get("elevation"),
            }
        )

    if path_points and start_point:
        path_points[0]["name"] = start_point.get("name", path_points[0].get("name", ""))

    if path_points and end_point:
        path_points[-1]["name"] = end_point.get("name", path_points[-1].get("name", ""))

    return path_points


def build_route_positions(path_ids, node_lookup):
    """Współrzędne [lat, lng] kolejnych węzłów do narysowania linii trasy."""
    positions = []

    for node_id in path_ids:
        node = node_lookup.get(node_id)

        if node is None:
            continue

        lat = node.get("lat")
        lng = node.get("lng", node.get("lon"))

        if lat is None or lng is None:
            continue

        positions.append([lat, lng])

    return positions


def build_single_route_response(
    algorithm_key,
    algorithm_label,
    route_result,
    node_lookup,
    start_point,
    end_point,
    criterion,
):
    """Opis jednej trasy w odpowiedzi API; parametry trasy są w ``totals``."""
    path_ids = route_result["path"]

    return {
        "algorithm": algorithm_key,
        "label": algorithm_label,
        "criterion": criterion,
        "path": build_route_points(path_ids, node_lookup, start_point, end_point),
        "positions": build_route_positions(path_ids, node_lookup),
        "path_ids": path_ids,
        "route_weight": route_result["route_weight"],
        "totals": route_result["totals"],
        "raw_totals": route_result.get("raw_totals"),
        "metrics": route_result.get("metrics", {}),
        "profile_evaluation": route_result.get("profile_evaluation") or {},
        "warnings": route_result.get("warnings", []),
        "trail_conditions_url": route_result.get("trail_conditions_url"),
        "recommendation_status": route_result.get("recommendation_status", "recommended"),
        "personalization_enabled": route_result.get("personalization_enabled", True),
        "message": route_result.get("message"),
    }


@map_bp.route("/points", methods=["GET"])
def get_points():
    try:
        return jsonify({"success": True, "points": load_points()})
    except Exception:
        current_app.logger.exception("Nie udało się wczytać punktów mapy")
        return jsonify(success=False, message="Nie udało się pobrać punktów mapy."), 500


def load_route_profile():
    """Gość korzysta z trybu ogólnego; profil pobieramy wyłącznie z sesji."""
    user_id = current_user_id()
    if user_id is None:
        return {}, False
    try:
        from database import get_user_profile

        return get_user_profile(user_id), True
    except Exception:
        current_app.logger.exception("Nie udało się pobrać profilu do planowania trasy")
        return {}, False


def combine_route_legs(key, legs, stops, context, criterion, limits, personalized):
    path = list(legs[0]["path"])
    stop_indexes = [0, len(path) - 1]
    for leg in legs[1:]:
        path.extend(leg["path"][1:])
        stop_indexes.append(len(path) - 1)

    totals = calculate_route_totals(
        path, context.edges, context.nodes, context.points,
        edge_map=context.edges_by_nodes, node_lookup=context.nodes_by_id, round_values=False,
    )
    metrics = {
        field: sum(leg["metrics"].get(field, 0) for leg in legs)
        for field in SearchMetrics.ADDITIVE_FIELDS
    }
    evaluation, extra = {}, {}
    if key == "custom_hikeup":
        extra["personalization_enabled"] = personalized
        leg_metrics = [leg["metrics"] for leg in legs]
        for field in (
            "internal_searches", "internal_searches_succeeded", "internal_searches_failed",
            "candidates_generated", "candidates_unique", "candidates_eligible", "shelter_attempts",
            "candidate_totals_time_ns", "additional_selection_time_ns",
        ):
            metrics[field] = sum(values.get(field, 0) for values in leg_metrics)
        metrics["baseline_reused_by_leg"] = [values.get("baseline_reused", False) for values in leg_metrics]
        metrics["baseline_reused"] = any(metrics["baseline_reused_by_leg"])
        baseline_times = [values.get("baseline_search_time_ns") for values in leg_metrics]
        metrics["baseline_search_time_ns"] = (
            None if None in baseline_times else sum(baseline_times)
        )
        metrics["selected_candidate_sources_by_leg"] = [
            values.get("selected_candidate_sources", []) for values in leg_metrics
        ]
        if personalized:
            shortest = sum(leg["metrics"]["shortest_distance_km"] for leg in legs)
            evaluation = evaluate_route_profile(
                path, totals, context.edges_by_nodes, limits,
                totals["distance_km"] / shortest if shortest else None,
            )
            extra["recommendation_status"] = (
                "recommended"
                if evaluation["within_safety_limits"] and evaluation["reasonable_detour"]
                else "difficult_route"
            )
            if (evaluation["constraint_checks"]["max_difficulty"]["status"] == "unverified"
                    and not evaluation["safety_violations"] and evaluation["reasonable_detour"]):
                extra.update(recommendation_status="unverified_route",
                             message="Limit trudności niezweryfikowany.")
            elif extra["recommendation_status"] == "difficult_route":
                extra["message"] = FALLBACK_MESSAGE
            evaluation["recommendation_status"] = extra["recommendation_status"]
            leg_evaluations = [leg["profile_evaluation"] for leg in legs]
            evaluation["candidate_count"] = sum(leg["candidate_count"] for leg in leg_evaluations)
            evaluation["selected_candidate_sources_by_leg"] = [
                leg["selected_candidate_sources"] for leg in leg_evaluations
            ]
            evaluation["shelter_preference_enabled"] = limits["prefer_shelters"]
            evaluation["shelter_preference_matched"] = any(
                leg["profile_evaluation"].get("shelter_preference_matched") for leg in legs
            )
        else:
            extra["recommendation_status"] = "unpersonalized"
            evaluation = legs[0]["profile_evaluation"]
            extra["message"] = evaluation["message"]

    result = build_algorithm_result(
        key, path, round_route_totals(totals), metrics, criterion, sum(leg["route_weight"] for leg in legs),
        profile_evaluation=evaluation, warnings=evaluation.get("warnings"), extra=extra,
        raw_totals=totals,
        raw_route_weight=sum(leg.get("raw_totals", {}).get("route_weight", leg["route_weight"])
                             for leg in legs),
    )
    return result, list(zip(stop_indexes[1:-1], stops[1:-1]))


@map_bp.route("/route", methods=["POST"])
def route():
    """Wyznacza cztery warianty dla ID startu, celu i opcjonalnego kryterium."""
    try:
        data = request.get_json() or {}
        try:
            stop_ids = route_input(data)
        except (ValidationError, ValueError) as error:
            return jsonify(success=False, message=str(error)), 400

        profile, personalization_enabled = (
            ({}, False) if data.get("personalization_enabled") is False else load_route_profile()
        )
        criterion = data.get("criterion") or "time"
        validate_criterion(criterion)
        user_limits = apply_shelter_preference(
            get_limits(profile.get("experience_level"), profile.get("custom_limits")),
            profile.get("prefer_shelters", False),
        )

        context_was_cached = routing_context_is_cached()
        context_start_time = time.perf_counter()
        context = load_routing_context()
        context_load_time_ms = round((time.perf_counter() - context_start_time) * 1000, 3)
        stops = [context.points_by_id.get(point_id) for point_id in stop_ids]
        if any(point is None for point in stops):
            return jsonify(success=False, message=(
                "Wybrany punkt nie istnieje lub nie jest dostępny do planowania. "
                "Wybierz punkt z aktualnej listy przy sieci szlaków."
            )), 404

        start_point, *waypoints, end_point = stops
        routing_stops = [
            resolve_routing_node(point, context.nodes_by_id) for point in stops
        ]
        if any(node is None for node in routing_stops):
            return jsonify(success=False, message=(
                "Nie znaleziono pobliskiego węzła szlaku dla wybranych punktów. "
                "Nie można wyznaczyć trasy do odległego miejsca poza siecią."
            )), 404

        legs = list(zip(routing_stops, routing_stops[1:]))
        if waypoints and any(left == right for left, right in legs):
            return jsonify(success=False, message="Kolejne punkty prowadzą do tego samego węzła szlaku."), 400

        shelters = context.shelters
        routes, algorithm_legs, algorithm_errors = [], {}, {}
        for config in ROUTE_ALGORITHMS:
            key = config["key"]
            if data.get("algorithm", key) != key:
                continue
            try:
                results = []
                dijkstra_legs = algorithm_legs.get("dijkstra")
                for index, (left, right) in enumerate(legs):
                    options = {"points": context.points, "routing_context": context}
                    if key == "custom_hikeup":
                        options.update(
                            user_limits=user_limits,
                            baseline_route=({**dijkstra_legs[index], "_routing_context": context}
                                            if dijkstra_legs else None),
                            personalization_enabled=personalization_enabled,
                        )
                    result = config["function"](
                        context.nodes, context.edges, left, right, criterion, **options,
                    )
                    if result is None:
                        algorithm_errors[key] = f"Nie znaleziono trasy dla etapu {index + 1}."
                        break
                    if not isinstance(result, dict) or "path" not in result:
                        raise TypeError("Algorytm musi zwrócić słownik z polem 'path'.")
                    results.append(result)
                if len(results) != len(legs):
                    continue
                algorithm_legs[key] = results
                response_start = time.perf_counter_ns()
                result, stop_positions = results[0], []
                if waypoints:
                    result, stop_positions = combine_route_legs(
                        key, results, stops, context, criterion, user_limits, personalization_enabled,
                    )
                response = build_single_route_response(
                    algorithm_key=key, algorithm_label=config["label"], route_result=result,
                    node_lookup=context.nodes_by_id,
                    start_point=start_point, end_point=end_point, criterion=criterion,
                )
                response["visited_shelters"] = visited_shelters(response["path_ids"], shelters)
                response["nearby_shelters"] = list_shelters_near_route(
                    response["path_ids"], context.nodes, context.points,
                    node_lookup=context.nodes_by_id,
                )
                if key == "custom_hikeup" and personalization_enabled:
                    evaluation = response["profile_evaluation"]
                    visits = response["visited_shelters"]
                    evaluation["visited_shelters"] = visits
                    evaluation["shelters_visited_count"] = len({item["routing_node_id"] for item in visits})
                    evaluation["shelter_preference_matched"] = (
                        evaluation["shelter_preference_enabled"] and bool(visits)
                        and individual_limits_allow_candidate(evaluation)
                    )
                for index, point in stop_positions:
                    response["path"][index]["name"] = point["name"]
                response["api_response_preparation_time_ns"] = time.perf_counter_ns() - response_start
                routes.append(response)
            except Exception:
                algorithm_errors[key] = "Wewnętrzny błąd algorytmu."
                current_app.logger.exception("Błąd algorytmu %s", key)

        if not routes:
            return jsonify(success=False, message=(
                "Nie znaleziono połączenia między wybranymi punktami przy uwzględnieniu "
                "ograniczeń dostępu. Odcinki sezonowe i warunkowe są wyłączone z planowania."
            ), algorithm_errors=algorithm_errors), 404

        return jsonify(
            success=True, routes=routes, algorithm_errors=algorithm_errors,
            start_point=start_point, end_point=end_point,
            waypoints=waypoints, routing_start=routing_stops[0], routing_end=routing_stops[-1], criterion=criterion,
            personalization_enabled=personalization_enabled,
            preprocessing_metrics={
                "routing_context_load_ms": context_load_time_ms,
                "routing_context_cache_hit": context_was_cached,
                "nodes_count": len(context.nodes_by_id), "edges_count": len(context.edges),
            },
        )
    except Exception:
        current_app.logger.exception("Błąd endpointu /api/route")
        return jsonify(success=False, message="Wystąpił błąd serwera podczas wyznaczania trasy."), 500
