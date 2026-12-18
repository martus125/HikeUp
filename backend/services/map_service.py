"""Wczytywanie danych mapy i przypisywanie punktów do węzłów grafu szlaków."""
import math
from functools import lru_cache

from algorithms.heuristics import haversine_km
from config import FULL_MAP_FILE, POI_FILE
from models.point_types import normalize_point_type
from services.json_files import read_json

# Tolerancja dopasowania geometrycznego; nie potwierdza dostępności ani bezpieczeństwa.
MAX_POI_SNAP_DISTANCE_M = 100.0


@lru_cache(maxsize=None)
def load_json(file_path):
    return read_json(file_path)


def normalize_collection(data, key_names=("points", "nodes")):
    """Zwraca listę rekordów niezależnie od tego, czy plik zawiera listę, czy słownik."""
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in key_names:
            if isinstance(data.get(key), list):
                return data[key]

            if isinstance(data.get(key), dict):
                return [
                    {"id": item_id, **item}
                    for item_id, item in data[key].items()
                    if isinstance(item, dict)
                ]

        return [
            {"id": item_id, **item}
            for item_id, item in data.items()
            if isinstance(item, dict)
        ]

    return []


@lru_cache(maxsize=1)
def load_points():
    """Wczytuje punkty wyświetlane na mapie.

    Pomija punkty, które data_pipeline/assign_points.py oznaczył jako odległe od
    sieci szlaków (nearest_routing_node_id = null).
    """
    return [
        {**point, "type": normalize_point_type(point.get("type"))}
        for point in normalize_collection(load_json(POI_FILE))
        if not ("nearest_routing_node_id" in point and point["nearest_routing_node_id"] is None)
    ]


@lru_cache(maxsize=1)
def load_full_map():
    data = load_json(FULL_MAP_FILE)

    return {
        "nodes": normalize_collection(data.get("nodes", [])),
        "edges": normalize_collection(data.get("edges", []), key_names=("edges",)),
    }


def nearest_routing_node_id(point):
    """Zwraca zapisany identyfikator węzła grafu przypisanego do punktu."""
    if not isinstance(point, dict):
        return point

    return (
        point.get("routing_node_id")
        or point.get("nearest_routing_node_id")
        or point.get("node_id")
        or point.get("nearest_node")
        or point.get("id")
    )


def get_lat_lng(point):
    if not isinstance(point, dict):
        return None, None

    lat = point.get("lat") or point.get("latitude")
    lng = point.get("lng") or point.get("lon") or point.get("longitude")

    try:
        return float(lat), float(lng)
    except (TypeError, ValueError):
        return None, None


def distance_m(first, second):
    """Odległość w linii prostej między dwoma punktami w metrach."""
    (lat1, lng1), (lat2, lng2) = get_lat_lng(first), get_lat_lng(second)
    return 1000 * haversine_km({"lat": lat1, "lng": lng1}, {"lat": lat2, "lng": lng2})


def find_nearest_routing_node_id(point, nodes_by_id):
    point_lat, point_lng = get_lat_lng(point)

    if point_lat is None or point_lng is None:
        return None

    nearest_id = None
    nearest_distance = float("inf")

    for node_id, node in nodes_by_id.items():
        node_lat, node_lng = get_lat_lng(node)

        if node_lat is None or node_lng is None:
            continue

        distance = haversine_km(
            {"lat": point_lat, "lng": point_lng},
            {"lat": node_lat, "lng": node_lng},
        )

        if distance < nearest_distance:
            nearest_distance = distance
            nearest_id = node_id

    return nearest_id


def resolve_routing_node(point, nodes_by_id):
    """Przypisuje punkt do węzła grafu odległego najwyżej o MAX_POI_SNAP_DISTANCE_M."""
    routing_node_id = nearest_routing_node_id(point)

    if routing_node_id not in nodes_by_id:
        routing_node_id = find_nearest_routing_node_id(point, nodes_by_id)

    node = nodes_by_id.get(routing_node_id)
    coordinates = (*get_lat_lng(point), *get_lat_lng(node))
    if any(value is None or not math.isfinite(value) for value in coordinates):
        return None
    if distance_m(point, node) > MAX_POI_SNAP_DISTANCE_M:
        return None

    return routing_node_id


def normalize_position(position):
    if isinstance(position, dict):
        lat = position.get("lat") or position.get("latitude")
        lng = position.get("lng") or position.get("lon") or position.get("longitude")
    elif isinstance(position, (list, tuple)) and len(position) >= 2:
        lat = position[0]
        lng = position[1]
    else:
        return None

    try:
        lat = float(lat)
        lng = float(lng)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(lat) or not math.isfinite(lng):
        return None

    return [lat, lng]


def extract_edge_geometry(edge, reversed_direction=False):
    """Zwraca współrzędne przebiegu krawędzi zgodnie z kierunkiem przejścia."""
    if not isinstance(edge, dict):
        return []

    geometry = (
        edge.get("geometry")
        or edge.get("path")
        or edge.get("points")
        or edge.get("coordinates")
    )

    if not isinstance(geometry, list):
        return []

    positions = [normalize_position(position) for position in geometry]
    positions = [position for position in positions if position is not None]

    if reversed_direction:
        positions.reverse()

    return positions
