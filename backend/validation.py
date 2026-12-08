"""Validation at the HTTP boundary, before database writes or graph lookups."""
import math
import re

from algorithms.weights import validate_criterion
from models.experience_config import EXPERIENCE_LIMITS, ROUTE_PREFERENCE_CRITERIA


CUSTOM_LIMIT_RANGES = {
    "max_elevation_gain_m": (1, 10000),
    "absolute_max_slope_percent": (5, 100),
    "max_difficulty": (1, 6),
}


class ValidationError(ValueError):
    pass


def text(value, field, maximum=255):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValidationError(f"{field}: wymagany niepusty tekst (maks. {maximum} znaków).")
    return value.strip()


def email_address(value):
    value = text(value, "Email").lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValidationError("Podaj poprawny adres email.")
    return value


def password_value(value, registration=False):
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ValidationError("Hasło: wymagany tekst o długości do 1024 znaków.")
    if registration and len(value) < 6:
        raise ValidationError("Hasło powinno mieć co najmniej 6 znaków.")
    return value


def profile_data(data):
    age = data.get("age_years")
    if age == "" or age is None:
        age = None
    elif type(age) is not int or not 1 <= age <= 120:
        raise ValidationError("Wiek musi być liczbą całkowitą od 1 do 120.")
    level = data.get("experience_level")
    preference = data.get("route_preference")
    if level is None:
        level = ""
    if preference is None:
        preference = ""
    if not isinstance(level, str) or (level and level not in EXPERIENCE_LIMITS):
        raise ValidationError("Nieprawidłowy poziom doświadczenia.")
    if not isinstance(preference, str) or (preference and preference not in ROUTE_PREFERENCE_CRITERIA):
        raise ValidationError("Nieprawidłowa preferencja trasy.")
    shelters = data.get("prefer_shelters", False)
    if type(shelters) is not bool:
        raise ValidationError("Preferencja schronisk musi mieć wartość true lub false.")
    custom_limits = data.get("custom_limits")
    if "custom_limits" in data:
        if not isinstance(custom_limits, dict) or custom_limits.keys() - CUSTOM_LIMIT_RANGES.keys():
            raise ValidationError("Nieprawidłowe pola własnych limitów.")
        for key, value in custom_limits.items():
            minimum, maximum = CUSTOM_LIMIT_RANGES[key]
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValidationError(f"{key}: podaj liczbę całkowitą od {minimum} do {maximum}.")
    return age, level, preference, shelters, custom_limits


MAX_WAYPOINTS = 5
ROUTE_ALGORITHM_IDS = frozenset({"dijkstra", "astar", "greedy", "custom_hikeup"})


def validate_algorithm(value):
    if not isinstance(value, str) or value not in ROUTE_ALGORITHM_IDS:
        raise ValidationError("Nieznany algorytm wyznaczania trasy.")
    return value


def itinerary_ids(data, start_key, end_key):
    start = text(data.get(start_key), "Punkt początkowy")
    end = text(data.get(end_key), "Punkt końcowy")
    waypoints = data.get("waypoints", [])
    if not isinstance(waypoints, list) or len(waypoints) > MAX_WAYPOINTS:
        raise ValidationError(f"Trasa może mieć najwyżej {MAX_WAYPOINTS} punktów pośrednich.")
    points = [start, *(text(point, "Punkt pośredni") for point in waypoints), end]
    if any(left == right for left, right in zip(points, points[1:])):
        raise ValidationError("Kolejne punkty trasy muszą być różne.")
    return points


def route_input(data):
    """Sprawdza punkty i kryterium; tożsamość pochodzi wyłącznie z sesji."""
    points = itinerary_ids(data, "start", "end")
    if "criterion" in data and data["criterion"] is not None:
        validate_criterion(data["criterion"])
    if "algorithm" in data:
        validate_algorithm(data["algorithm"])
    return points


def favorite_data(data):
    result = {key: text(data.get(key), label) for key, label in (
        ("route_name", "Nazwa trasy"), ("start_point_name", "Nazwa startu"),
        ("end_point_name", "Nazwa celu"))}
    for key in ("distance_km", "time_min", "elevation_gain_m"):
        value = data.get(key)
        if (type(value) not in (int, float) or not 0 <= value <= 1_000_000
                or not math.isfinite(value)):
            raise ValidationError(f"{key}: wymagana nieujemna liczba do 1000000.")
        result[key] = value
    try:
        result["criterion"] = validate_criterion(data.get("criterion"))
    except ValueError as error:
        raise ValidationError(str(error)) from error
    path = data.get("path")
    if not isinstance(path, dict):
        raise ValidationError("Ścieżka musi być obiektem zawierającym start_id, end_id i node_ids.")
    start, *waypoints, end = itinerary_ids(path, "start_id", "end_id")
    ids = path.get("node_ids")
    if not isinstance(ids, list) or not 2 <= len(ids) <= 200_000:
        raise ValidationError("Ścieżka musi zawierać od 2 do 200000 identyfikatorów węzłów.")
    ids = [text(node, "Identyfikator węzła") for node in ids]
    result["path"] = {"start_id": start, "end_id": end, "node_ids": ids}
    if "algorithm" in path:
        result["path"]["algorithm"] = validate_algorithm(path["algorithm"])
    if waypoints:
        result["path"]["waypoints"] = waypoints
    return result


def saved_path_exists(path, context):
    from services.map_service import resolve_routing_node

    start = context.points_by_id.get(path["start_id"])
    end = context.points_by_id.get(path["end_id"])
    ids = path["node_ids"]
    if start is None or end is None or any(node not in context.node_ids for node in ids):
        raise ValidationError("Ścieżka zawiera nieistniejące punkty lub węzły.")
    if (resolve_routing_node(start, context.nodes, context.node_ids) != ids[0]
            or resolve_routing_node(end, context.nodes, context.node_ids) != ids[-1]):
        raise ValidationError("Końce ścieżki nie odpowiadają wybranym punktom.")
    interior = iter(ids[1:-1])
    for point_id in path.get("waypoints", []):
        node_id = resolve_routing_node(context.points_by_id.get(point_id), context.nodes, context.node_ids)
        if node_id is None or node_id not in interior:
            raise ValidationError("Ścieżka nie przechodzi przez wybrane punkty pośrednie w podanej kolejności.")
    if any(not any(item["node"] == end for item in context.graph.get(start, []))
           for start, end in zip(ids, ids[1:])):
        raise ValidationError("Ścieżka zawiera niepołączone węzły.")
