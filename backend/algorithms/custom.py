import heapq
import math
from time import perf_counter_ns

from algorithms.access import difficulty_is_known
from algorithms import weights
from algorithms.heuristics import build_node_map
from algorithms.common import (
    SHELTER_TYPES, SearchMetrics, arc_weight_getter, build_algorithm_result, build_edge_map,
    build_graph, calculate_route_totals,
    make_directional_edge, reconstruct_path, round_route_totals,
)
from algorithms.weights import (
    MAX_REASONABLE_SLOPE_PERCENT, as_number, custom_hikeup_edge_weight,
    edge_weight, get_slope_percent, validate_criterion,
)
from models.experience_config import (
    PROFILE_MATCH_WEIGHTS, get_limits,
)
from services.map_service import resolve_routing_node


def _path_cost(path, edge_lookup, criterion):
    """Sumuje koszt ścieżki według wybranego kryterium."""
    return sum(
        edge_weight(make_directional_edge(edge_lookup[(start, end)], start, end), criterion)
        for start, end in zip(path, path[1:])
        if (start, end) in edge_lookup
    )


def _search_graph(graph, start, targets, weight_function, metrics, edge_allowed=None):
    """Przeszukiwanie jednokosztowe, kończone po osiągnięciu wszystkich celów.

    Dla jednego celu działa jak zwykła Dijkstra. Przy kilku celach przebieg do
    momentu zdjęcia każdego z nich z kolejki jest taki sam jak w osobnym
    wyszukiwaniu, a koszty łuków są nieujemne, więc ścieżki do celów są
    identyczne jak przy wyszukiwaniu każdego celu osobno.
    """
    remaining = set(targets)
    scores, previous = {start: 0.0}, {start: None}
    queue = [(0.0, start)]
    metrics.queue_pushes += 1
    while queue:
        score, current = heapq.heappop(queue)
        if score > scores.get(current, float("inf")):
            continue
        metrics.visited_nodes += 1
        if current in remaining:
            remaining.discard(current)
            if not remaining:
                break
        for arc in graph.get(current, []):
            metrics.analyzed_edges += 1
            neighbor = arc.node
            if edge_allowed is not None and not edge_allowed(arc.edge):
                continue
            new_score = score + weight_function(arc)
            if new_score >= scores.get(neighbor, float("inf")):
                continue
            scores[neighbor], previous[neighbor] = new_score, current
            heapq.heappush(queue, (new_score, neighbor))
            metrics.queue_pushes += 1
    return scores, previous


def _build_profile_edge_filter(limits):
    """Stałe progi są odczytywane raz, a nie przy każdej krawędzi."""
    difficulty_limit = max(1.0, as_number(limits.get("max_difficulty"), 4))
    slope_limit = max(
        as_number(limits.get("max_slope_percent"), 25),
        as_number(limits.get("absolute_max_slope_percent"), MAX_REASONABLE_SLOPE_PERCENT),
    )
    reasonable_slope = as_number(
        limits.get("max_reasonable_slope_percent"), MAX_REASONABLE_SLOPE_PERCENT,
    )

    def check(edge):
        difficulty = max(1.0, as_number(edge.get("difficulty"), 1))
        slope = min(get_slope_percent(edge), reasonable_slope)
        return (not difficulty_is_known(edge) or difficulty <= difficulty_limit) and slope <= slope_limit

    # Ten sam filtr sprawdza odcinek w kilku wyszukiwaniach jednego zapytania,
    # więc wynik jest zapamiętywany. Pamięć znika razem z filtrem po zapytaniu.
    decisions = {}

    def allowed(edge):
        key = id(edge)
        decision = decisions.get(key)
        if decision is None:
            decision = decisions[key] = check(edge)
        return decision

    return allowed


GLOBAL_LIMITS = {
    "max_distance_km": ("distance_km", "km", "max_distance_exceeded"),
    "max_time_min": ("time_min", "min", "max_time_exceeded"),
    "max_elevation_loss_m": ("elevation_loss_m", "m", "max_elevation_loss_exceeded"),
}
FALLBACK_MESSAGE = (
    "Wśród analizowanych wariantów nie znaleziono trasy spełniającej wymagania. "
    "Pokazano najlepiej dopasowaną dostępną trasę."
)


def _exceeds(value, limit):
    return value > limit and not math.isclose(value, limit, rel_tol=1e-12)


def route_difficulty_for_selection(totals):
    known = totals["max_known_sac"] or 0
    return max(known, weights.UNKNOWN_SAC_COST) if totals["unknown_difficulty_edges"] else known


def evaluate_route_profile(path, totals, edge_lookup, user_limits, detour_ratio=None):
    """Sprawdza ograniczenia i oblicza ocenę dopasowania gotowej trasy."""
    max_slope = max(5.0, as_number(user_limits.get("max_slope_percent"), 25))
    absolute_slope = max(max_slope, as_number(
        user_limits.get("absolute_max_slope_percent"), MAX_REASONABLE_SLOPE_PERCENT,
    ))
    max_difficulty = max(1.0, as_number(user_limits.get("max_difficulty"), 4))
    max_gain = max(0.0, as_number(user_limits.get("max_elevation_gain_m"), 700))
    max_steep = max(0.0, as_number(user_limits.get("max_consecutive_steep"), 1000))
    max_detour = max(1.0, as_number(user_limits.get("max_detour_ratio"), 1.35))
    absolute_detour = max(max_detour, as_number(
        user_limits.get("max_acceptable_detour_ratio"), max_detour,
    ))
    reasonable_slope = max(max_slope, as_number(
        user_limits.get("max_reasonable_slope_percent"), MAX_REASONABLE_SLOPE_PERCENT,
    ))
    current_steep = longest_steep = steep_distance = invalid_slopes = 0
    for start, end in zip(path, path[1:]):
        source = edge_lookup.get((start, end))
        if source is None:
            continue
        edge = make_directional_edge(source, start, end)
        distance = max(0.0, as_number(edge.get("distance_km"), 0) * 1000)
        raw_slope = get_slope_percent(edge)
        invalid_slopes += raw_slope > reasonable_slope
        if min(raw_slope, reasonable_slope) > max_slope:
            current_steep += distance
            steep_distance += distance
            longest_steep = max(longest_steep, current_steep)
        else:
            current_steep = 0.0

    effective_slope = min(totals["max_slope_percent"], reasonable_slope)
    elevation_exceeded = max_gain > 0 and _exceeds(totals["elevation_gain_m"], max_gain)
    known_sac = totals["max_known_sac"]
    selection_sac = route_difficulty_for_selection(totals)
    difficulty_exceeded = known_sac is not None and _exceeds(known_sac, max_difficulty)
    difficulty_unverified = not difficulty_exceeded and totals["unknown_difficulty_edges"] > 0
    absolute_slope_exceeded = _exceeds(effective_slope, absolute_slope)
    steep_exceeded = max_steep > 0 and _exceeds(longest_steep, max_steep)
    detour_exceeded = detour_ratio is not None and detour_ratio > max_detour
    detour_unreasonable = detour_ratio is not None and detour_ratio > absolute_detour
    # Kolejność kontroli zachowuje kolejność komunikatów i naruszeń. Preferowane
    # nachylenie nie jest osobnym limitem: pojedynczy stromy odcinek występuje na
    # prawie każdej tatrzańskiej trasie. Działa przez karę w koszcie i przez limit
    # długości ciągłego stromego fragmentu (steep_section_exceeded).
    checks = [
        ("absolute_max_slope_exceeded", absolute_slope_exceeded,
         "Trasa przekracza bezwzględną granicę nachylenia profilu.", True),
        ("max_difficulty_exceeded", difficulty_exceeded,
         f"Trasa zawiera odcinek o trudności {known_sac}, "
         f"a limit profilu wynosi {max_difficulty:g}.", True),
        ("elevation_gain_exceeded", elevation_exceeded,
         f"Przewyższenie przekracza limit profilu o {round(totals['elevation_gain_m'] - max_gain)} m.", True),
        ("steep_section_exceeded", steep_exceeded,
         "Najdłuższy stromy fragment przekracza limit profilu.", True),
        ("detour_ratio_exceeded", detour_exceeded,
         "Łagodniejszy wariant przekracza preferowany limit objazdu.", False),
        ("detour_unreasonable", detour_unreasonable,
         "Objazd jest zbyt długi, aby uznać go za rozsądną alternatywę.", False),
    ]
    violations, safety_violations, warnings = [], [], []
    for name, exceeded, message, safety in checks:
        if exceeded:
            violations.append(name)
            warnings.append(message)
            if safety:
                safety_violations.append(name)
    checks_by_limit = {
        "absolute_max_slope_percent": (effective_slope, absolute_slope, "%", "absolute_max_slope_exceeded"),
        "max_difficulty": (known_sac, max_difficulty, "SAC", "max_difficulty_exceeded"),
    }
    if max_gain > 0:
        checks_by_limit["max_elevation_gain_m"] = (
            totals["elevation_gain_m"], max_gain, "m", "elevation_gain_exceeded",
        )
    if max_steep > 0:
        checks_by_limit["max_consecutive_steep_m"] = (
            longest_steep, max_steep, "m", "steep_section_exceeded",
        )
    for setting, (field, unit, code) in GLOBAL_LIMITS.items():
        limit = user_limits.get(setting)
        if limit is None:
            continue
        actual = totals[field]
        checks_by_limit[setting] = (actual, limit, unit, code)
        if _exceeds(actual, limit):
            safety_violations.append(code)
            violations.append(code)
            warnings.append(f"Przekroczono limit {setting}: {actual:.6g} {unit}, limit {limit:g} {unit}.")
    if detour_ratio is not None:
        checks_by_limit["max_acceptable_detour_ratio"] = (
            detour_ratio, absolute_detour, "×", "detour_unreasonable",
        )
    custom_keys = user_limits.get("custom_limits", {}).keys()
    constraint_checks = {
        key: {"code": code, "limit": limit, "actual": actual, "unit": unit,
              "excess": actual - limit if code in violations else 0.0,
              "met": code not in violations, "individual": key in custom_keys}
        for key, (actual, limit, unit, code) in checks_by_limit.items()
    }
    difficulty_check = constraint_checks["max_difficulty"]
    difficulty_check["status"] = (
        "exceeded" if difficulty_exceeded else "unverified" if difficulty_unverified else "met"
    )
    if difficulty_unverified:
        difficulty_check.update(met=None, excess=None)

    selection_safety_violations = list(safety_violations)
    if not difficulty_exceeded and _exceeds(selection_sac, max_difficulty):
        selection_safety_violations.append("max_difficulty_exceeded")

    if invalid_slopes:
        warnings.append("Na trasie wykryto niewiarygodne dane nachylenia; "
                        "ich wpływ na wybór trasy został ograniczony.")

    score = 0.0
    components = [
        (effective_slope, max_slope, PROFILE_MATCH_WEIGHTS["slope"]),
        (selection_sac, max_difficulty, PROFILE_MATCH_WEIGHTS["difficulty"]),
        (as_number(totals.get("elevation_gain_m"), 0), max_gain, PROFILE_MATCH_WEIGHTS["elevation"]),
        (detour_ratio if detour_ratio is not None else 0, max_detour, PROFILE_MATCH_WEIGHTS["detour"]),
    ]
    for value, limit, weight in components:
        if limit <= 0 or value <= limit:
            score += weight
        else:
            excess = (value - limit) / max(limit, 1.0)
            score += weight * max(0.0, 1.0 - excess)
    if as_number(user_limits.get("shelter_bonus_factor"), 0) <= 0 or totals.get("shelters_count", 0) > 0:
        score += PROFILE_MATCH_WEIGHTS["shelters"]

    limits = {
        "max_slope_percent": max_slope, "absolute_max_slope_percent": absolute_slope,
        "max_difficulty": max_difficulty, "max_elevation_gain_m": max_gain,
        "max_consecutive_steep_m": max_steep,
        "preferred_elevation_per_hour": as_number(user_limits.get("preferred_elevation_per_hour"), 250),
        "max_detour_ratio": max_detour, "max_acceptable_detour_ratio": absolute_detour,
        **{key: values[1] for key, values in checks_by_limit.items() if key in GLOBAL_LIMITS},
    }
    route = {key: totals[key] for key in (
        "max_slope_percent", "average_slope_percent", "max_difficulty",
        "average_difficulty", "elevation_gain_m", "shelters_count",
    )}
    route.update(steep_distance_m=round(steep_distance), max_consecutive_steep_m=round(longest_steep))
    return {
        "experience_level": user_limits.get("experience_level", "intermediate"),
        "custom_limits": user_limits.get("custom_limits", {}),
        "detour_ratio": round(detour_ratio, 3) if detour_ratio is not None else None,
        "limits": limits, "route": route, "violations": violations,
        "constraint_checks": constraint_checks,
        "safety_violations": safety_violations,
        "selection_safety_violations": selection_safety_violations, "warnings": warnings,
        "profile_match_score": round(max(0.0, min(100.0, score)), 1),
        "within_limits": not violations and not difficulty_unverified,
        "within_safety_limits": not safety_violations and not difficulty_unverified,
        "assessment_complete": totals.get("difficulty_known", False)
            and totals.get("unknown_access_distance_km", 0) == 0,
        "reasonable_detour": not detour_unreasonable,
        "detour_preference_exceeded": detour_exceeded,
    }


def map_shelters(nodes_by_id, points):
    """Przypisuje unikalne schroniska do węzłów grafu szlaków."""
    if isinstance(points, dict):
        points = points.values()
    shelters = {}
    for point in points or []:
        if point.get("type") not in SHELTER_TYPES:
            continue
        node_id = resolve_routing_node(point, nodes_by_id)
        if node_id is not None:
            shelter_id = point.get("id") or node_id
            shelters[shelter_id] = {"id": shelter_id, "name": point.get("name", ""),
                                    "routing_node_id": node_id}
    return list(shelters.values())


def individual_limits_allow_candidate(evaluation):
    return not any(check["code"] in evaluation["selection_safety_violations"]
                   for check in evaluation["constraint_checks"].values() if check["individual"])


def visited_shelters(path, shelters):
    path_nodes = set(path)
    return [shelter for shelter in shelters if shelter["routing_node_id"] in path_nodes]


def calculate_route(nodes, edges, start, end, criterion="time", user_limits=None,
                    baseline_route=None, points=None, routing_context=None,
                    personalization_enabled=True, *, metrics=None):
    """Tworzy warianty, ocenia ograniczenia i wybiera najlepszy z kandydatów."""
    call_start = perf_counter_ns()
    validate_criterion(criterion)
    prep_start = perf_counter_ns()
    graph = routing_context.graph if routing_context is not None else build_graph(edges)
    edge_lookup = routing_context.edges_by_nodes if routing_context is not None else build_edge_map(edges)
    node_lookup = routing_context.nodes_by_id if routing_context is not None else None
    metrics = metrics if metrics is not None else SearchMetrics()
    stats = metrics.custom = {
        "internal_searches": 0, "internal_searches_succeeded": 0, "internal_searches_failed": 0,
        "candidates_generated": 0, "candidates_unique": 0, "candidates_eligible": 0,
        "shelter_attempts": 0, "candidate_totals_time_ns": 0, "baseline_reused": False,
        "baseline_search_time_ns": 0, "additional_selection_time_ns": 0,
        "selected_candidate_sources": [],
    }
    selection_start = perf_counter_ns()
    metrics.graph_preparation_time_ns = selection_start - prep_start

    def finish_selection():
        metrics.finish_selection(selection_start)
        stats["additional_selection_time_ns"] = metrics.route_selection_time_ns
        if not stats["baseline_reused"]:
            stats["additional_selection_time_ns"] -= stats["baseline_search_time_ns"]

    if start not in graph or end not in graph:
        finish_selection()
        metrics.finish(call_start)
        return None

    limits = {**get_limits("intermediate"), **(user_limits or {})}

    def search_many(selected_criterion, route_start, route_ends, allowed_edges=None,
                    constrained=False, profile_weight=False, weight_override=None):
        """Jedno wyszukiwanie z ``route_start`` do wszystkich ``route_ends``."""
        search_start = perf_counter_ns()
        if weight_override is not None:
            weight = weight_override
        elif profile_weight:
            weight = lambda arc: custom_hikeup_edge_weight(
                arc.edge, selected_criterion, limits,
            )
        else:
            weight = arc_weight_getter(selected_criterion)
        allowed = allowed_edges
        if allowed is None and constrained:
            allowed = edge_filter
        scores, previous = _search_graph(
            graph, route_start, route_ends, weight, metrics,
            edge_allowed=allowed,
        )
        found = {
            route_end: (reconstruct_path(previous, route_end), scores[route_end])
            for route_end in route_ends if route_end in scores
        }
        metrics.search_time_ns += perf_counter_ns() - search_start
        stats["internal_searches"] += 1
        # Wyszukiwanie do kilku celów jest udane tylko wtedy, gdy dotarło do każdego.
        succeeded = len(found) == len(set(route_ends))
        stats["internal_searches_succeeded" if succeeded else "internal_searches_failed"] += 1
        return found

    def search(selected_criterion, constrained=False, profile_weight=False,
               route_start=start, route_end=end, allowed_edges=None, weight_override=None):
        found = search_many(
            selected_criterion, route_start, (route_end,), allowed_edges=allowed_edges,
            constrained=constrained, profile_weight=profile_weight,
            weight_override=weight_override,
        )
        return found.get(route_end, (None, None))

    def totals_for(path):
        key = tuple(path)
        if key not in totals_cache:
            totals_start = perf_counter_ns()
            totals_cache[key] = calculate_route_totals(
                path, edges, nodes=nodes, points=points,
                edge_map=edge_lookup, node_lookup=node_lookup, round_values=False,
            )
            stats["candidate_totals_time_ns"] += perf_counter_ns() - totals_start
        return totals_cache[key]

    totals_cache = {}
    baseline_path = baseline_route.get("path") if baseline_route else None
    reuse_baseline = bool(
        baseline_path and baseline_route.get("_routing_context") is routing_context
        and routing_context is not None and baseline_route.get("algorithm") == "dijkstra"
        and baseline_route.get("criterion") == criterion
        and baseline_path[0] == start and baseline_path[-1] == end
        and all((left, right) in edge_lookup for left, right in zip(baseline_path, baseline_path[1:]))
    )
    stats["baseline_reused"] = reuse_baseline
    if reuse_baseline:
        stats["baseline_search_time_ns"] = baseline_route.get("metrics", {}).get("route_selection_time_ns")
        baseline_weight = _path_cost(baseline_path, edge_lookup, criterion)
    else:
        baseline_path, baseline_weight = search(criterion)
        stats["baseline_search_time_ns"] = metrics.search_time_ns
    if not personalization_enabled:
        finish_selection()
        if not baseline_path:
            metrics.finish(call_start)
            return None
        stats["candidates_generated"] = stats["candidates_unique"] = 1
        stats["selected_candidate_sources"] = ["dijkstra_baseline"]
        totals = totals_for(baseline_path)
        metrics.result_totals_time_ns = stats["candidate_totals_time_ns"]
        stats["candidate_totals_time_ns"] = 0
        message = "Trasa ogólna według wybranego kryterium, bez ustawień profilu."
        evaluation = {
            "personalization_enabled": False, "experience_level": None,
            "recommendation_status": "unpersonalized", "message": message, "warnings": [],
        }
        metrics.finish(call_start)
        return build_algorithm_result(
            algorithm="custom_hikeup", path=baseline_path, totals=round_route_totals(totals), raw_totals=totals,
            criterion=criterion, route_weight=baseline_weight, profile_evaluation=evaluation,
            metrics={**metrics.as_dict(),
                     "baseline_reused": reuse_baseline, "personalization_enabled": False},
            warnings=[], extra={"personalization_enabled": False,
                                "recommendation_status": "unpersonalized", "message": message},
        )

    prefer_shelters = bool(limits.get("prefer_shelters", False))
    # Najpierw zwykły wariant profilowy; bliskość schroniska nie obniża kosztów.
    limits = {**limits, "prefer_shelters": False, "shelter_bonus_factor": 0.0}
    edge_filter = _build_profile_edge_filter(limits)
    candidate_paths = [("dijkstra_baseline", baseline_path)] if baseline_path else []
    distance_path = baseline_path
    if criterion != "distance" or not baseline_path:
        distance_path, _ = search("distance")
        if distance_path:
            candidate_paths.append(("shortest_distance_reference", distance_path))
    profile_path, _ = search(criterion, profile_weight=True)
    if profile_path:
        candidate_paths.append(("profile_weighted", profile_path))
    for selected_criterion in dict.fromkeys((criterion, "difficulty", "distance", "time", "elevation")):
        path, _ = search(selected_criterion, constrained=True)
        if path:
            candidate_paths.append((f"profile_constrained_{selected_criterion}", path))
    if limits.get("max_elevation_loss_m") is not None:
        path, _ = search(criterion, constrained=True, weight_override=lambda arc: (
            max(0.0, as_number(arc.edge.get("elevation_loss_m")))
        ))
        if path:
            candidate_paths.append(("profile_constrained_descent", path))
    if not candidate_paths:
        finish_selection()
        metrics.finish(call_start)
        return None

    baseline_distance = max(0.0, as_number(totals_for(distance_path).get("distance_km"), 0)) if distance_path else 0.0
    candidates, seen = [], {}
    for source, path in candidate_paths:
        key = tuple(path)
        if key in seen:
            seen[key]["sources"].append(source)
            continue
        totals = totals_for(path)
        detour = totals["distance_km"] / baseline_distance if baseline_distance > 0 else None
        candidate = {
            "sources": [source], "path": path, "totals": totals,
            "evaluation": evaluate_route_profile(path, totals, edge_lookup, limits, detour),
            "route_weight": _path_cost(path, edge_lookup, criterion),
        }
        seen[key] = candidate
        candidates.append(candidate)

    acceptable = [c for c in candidates if not c["evaluation"]["selection_safety_violations"]
                  and c["evaluation"]["reasonable_detour"]]
    preferred = [c for c in acceptable if not c["evaluation"]["detour_preference_exceeded"]]
    pool = preferred or acceptable
    rerouted = False
    shelter_reason = "preference_disabled"
    shelters = (
        routing_context.shelters if routing_context is not None
        else map_shelters(build_node_map(nodes), points)
    )
    shelter_ids = {shelter["routing_node_id"] for shelter in shelters
                   if shelter["routing_node_id"] in graph}
    if pool:
        selected = min(pool, key=lambda c: (c["route_weight"], c["totals"]["distance_km"],
                                            c["totals"]["unknown_difficulty_distance_km"]))
        status = "recommended"
        message = ("Znaleziono trasę przez schronisko, zgodną z limitami profilu."
                   if prefer_shelters and shelter_ids.intersection(selected["path"])
                   else "Znaleziono trasę odpowiednią dla profilu.")
        reason = "safe_within_preferred_detour" if preferred else "safe_within_acceptable_detour"
    else:
        reasonable = [c for c in candidates if c["evaluation"]["reasonable_detour"]]
        selected = min(reasonable or candidates, key=lambda c: (
            len(c["evaluation"]["selection_safety_violations"]), -c["evaluation"]["profile_match_score"],
            route_difficulty_for_selection(c["totals"]), c["totals"]["max_slope_percent"],
            c["totals"]["elevation_gain_m"], c["route_weight"],
            c["totals"]["unknown_difficulty_distance_km"],
        ))
        status = "difficult_route"
        message = FALLBACK_MESSAGE
        reason = "easiest_reasonable_route_to_requested_goal"

    if prefer_shelters:
        standard = selected
        reference = standard["totals"]
        # Przy trudnej trasie zachowujemy trudność i nachylenie wariantu podstawowego.
        shelter_edge_filter = edge_filter if pool else _build_profile_edge_filter({
            **limits, "max_difficulty": route_difficulty_for_selection(reference),
            "max_slope_percent": reference["max_slope_percent"] + 0.01,
            "absolute_max_slope_percent": reference["max_slope_percent"] + 0.01,
        })
        shelter_options = []
        shelter_reason = "no_shelter_variant_within_limits"
        # Odcinki start -> schronisko dla wszystkich schronisk z jednego
        # wyszukiwania; dają te same ścieżki co osobne wyszukiwania.
        other_shelters = [shelter_id for shelter_id in sorted(shelter_ids)
                          if shelter_id not in standard["path"]]
        first_legs = (search_many(criterion, start, other_shelters,
                                  allowed_edges=shelter_edge_filter)
                      if other_shelters else {})
        for shelter_id in sorted(shelter_ids):
            if shelter_id in standard["path"]:
                if individual_limits_allow_candidate(standard["evaluation"]):
                    shelter_options.append(standard)
                continue
            stats["shelter_attempts"] += 1
            first, _ = first_legs.get(shelter_id, (None, None))
            if not first:
                continue
            second, _ = search(criterion, allowed_edges=shelter_edge_filter,
                               route_start=shelter_id, route_end=end)
            if not second:
                continue
            path = first + second[1:]
            totals = totals_for(path)
            detour = totals["distance_km"] / baseline_distance if baseline_distance else None
            assessment = evaluate_route_profile(path, totals, edge_lookup, limits, detour)
            checks = {
                "individual_limits": individual_limits_allow_candidate(assessment),
                "profile_limits": (not assessment["selection_safety_violations"] if pool else
                    set(assessment["selection_safety_violations"]).issubset(standard["evaluation"]["selection_safety_violations"])),
                "detour_limit": assessment["reasonable_detour"],
                "slope_limit": totals["max_slope_percent"] <= reference["max_slope_percent"] + 1e-9,
                "consecutive_steep_limit": (limits.get("max_consecutive_steep", 0) <= 0
                    or assessment["route"]["max_consecutive_steep_m"] <= max(
                    standard["evaluation"]["route"]["max_consecutive_steep_m"],
                    standard["evaluation"]["limits"]["max_consecutive_steep_m"])),
                "distance_limit": totals["distance_km"] <= reference["distance_km"] * limits["shelter_preference_max_extra_ratio"] + 1e-9,
                "time_ratio_limit": totals["time_min"] <= reference["time_min"] * limits["shelter_preference_max_time_ratio"] + 1e-9,
                "extra_time_limit": totals["time_min"] <= reference["time_min"] + limits["shelter_preference_max_extra_time_min"] + 1e-9,
                "extra_ascent_limit": totals["elevation_gain_m"] <= reference["elevation_gain_m"] + limits["shelter_preference_max_extra_gain_m"] + 1e-9,
                "difficulty_limit": route_difficulty_for_selection(totals) <= route_difficulty_for_selection(reference),
            }
            candidate = {
                "shelter_node_id": shelter_id,
                "sources": ["via_shelter"], "path": path, "totals": totals,
                "evaluation": assessment,
                "route_weight": _path_cost(path, edge_lookup, criterion),
            }
            candidates.append(candidate)
            if all(checks.values()):
                shelter_options.append(candidate)
            # Zapis powodów odrzucenia umożliwia sprawdzenie decyzji w odpowiedzi API.
            candidate["shelter_rejection_reasons"] = [k for k, passed in checks.items() if not passed]
        if shelter_options:
            selected = min(shelter_options, key=lambda c: (c["route_weight"], c["totals"]["distance_km"],
                                            c["totals"]["unknown_difficulty_distance_km"]))
            rerouted = selected["path"] != standard["path"]
            shelter_reason = "shelter_node_visited_within_limits"
            if status == "difficult_route":
                message = FALLBACK_MESSAGE
                reason = "difficult_route_with_shelter_within_extra_limit"
            else:
                message = "Znaleziono trasę przez schronisko, zgodną z limitami profilu."
                reason = "safe_with_shelter_within_extra_limit"

    finish_selection()
    stats.update(
        candidates_generated=len(candidate_paths) + len(candidates) - len(seen),
        candidates_unique=len({tuple(candidate["path"]) for candidate in candidates}),
        candidates_eligible=len({
            tuple(candidate["path"]) for candidate in candidates
            if not candidate["evaluation"]["selection_safety_violations"]
            and candidate["evaluation"]["reasonable_detour"]
            and not candidate.get("shelter_rejection_reasons")
        }),
        selected_candidate_sources=selected["sources"],
    )

    if (selected["evaluation"]["constraint_checks"]["max_difficulty"]["status"] == "unverified"
            and not selected["evaluation"]["safety_violations"]
            and selected["evaluation"]["reasonable_detour"]):
        status = "unverified_route"
        message = "Limit trudności niezweryfikowany."

    evaluation = {
        **selected["evaluation"], "recommendation_status": status, "message": message,
        "selection_reason": reason, "shelter_preference_enabled": prefer_shelters,
        "shelter_preference_matched": (prefer_shelters and bool(shelter_ids.intersection(selected["path"]))
                                       and individual_limits_allow_candidate(selected["evaluation"])),
        "visited_shelters": visited_shelters(selected["path"], shelters),
        "shelters_visited_count": len(shelter_ids.intersection(selected["path"])),
        "shelter_preference_reason": shelter_reason,
        "shelter_rejected_variants": [
            {"shelter_node_id": c["shelter_node_id"], "reasons": c["shelter_rejection_reasons"]}
            for c in candidates if c.get("shelter_rejection_reasons")
        ],
        "shelter_preference_rerouted": rerouted, "candidate_count": len(candidates),
        "acceptable_candidate_count": sum(not c["evaluation"]["selection_safety_violations"]
                                          and c["evaluation"]["reasonable_detour"] for c in candidates),
        "selected_candidate_sources": selected["sources"],
        "warnings": list(selected["evaluation"]["warnings"]),
    }
    if status == "recommended" and not preferred:
        evaluation["warnings"].insert(0, "Wybrano dłuższą trasę, ponieważ pozostaje zgodna z "
                                     "profilem i mieści się w rozsądnej granicy objazdu.")
    if rerouted:
        evaluation["warnings"].insert(0, "Wybrano przejście przez schronisko w granicach "
                                     "dodatkowego dystansu, czasu i podejścia.")
    metrics.finish(call_start)
    extra = {"recommendation_status": status, "message": message}
    return build_algorithm_result(
        algorithm="custom_hikeup", path=selected["path"], totals=round_route_totals(selected["totals"]),
        raw_totals=selected["totals"],
        criterion=criterion, route_weight=selected["route_weight"],
        profile_evaluation=evaluation, warnings=evaluation["warnings"], extra=extra,
        metrics={**metrics.as_dict(), "detour_ratio": evaluation["detour_ratio"],
                 "shortest_distance_km": baseline_distance,
                 "candidate_count": len(candidates)},
    )
