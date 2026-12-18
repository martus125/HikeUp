import math
from dataclasses import asdict, dataclass
from operator import attrgetter
from time import perf_counter_ns

from algorithms.access import (
    TRAIL_CONDITIONS_URL, allowed_directions, difficulty_is_known, has_seasonal_restriction,
)
from algorithms.heuristics import haversine_km
from algorithms.weights import (
    as_number,
    edge_weight,
    estimate_hiking_time_minutes,
    get_slope_percent,
    validate_criterion,
)
from models.experience_config import SHELTER_PREFERENCE_RADIUS_M


SHELTER_ROUTE_RADIUS_M = 350.0
SHELTER_TYPES = frozenset({"shelter"})
ACCESS_POLICY = "seasonal_and_conditional_allowed_with_warning"


@dataclass
class SearchMetrics:
    """One route call's measurements, also available when it returns None."""
    visited_nodes: int = 0
    analyzed_edges: int = 0
    queue_pushes: int = 0
    execution_time_ms: float = 0.0

    graph_preparation_time_ns: int = 0
    route_selection_time_ns: int = 0
    search_time_ns: int = 0
    result_totals_time_ns: int = 0
    custom: dict | None = None

    ADDITIVE_FIELDS = (
        "visited_nodes", "analyzed_edges", "queue_pushes", "execution_time_ms",
        "graph_preparation_time_ns", "route_selection_time_ns", "search_time_ns",
        "result_totals_time_ns",
    )

    def as_dict(self):
        values = asdict(self)
        custom = values.pop("custom")
        return {**values, **(custom or {})}

    def finish_selection(self, selection_start, *, search_only=False):
        self.route_selection_time_ns = perf_counter_ns() - selection_start
        if search_only:
            self.search_time_ns = self.route_selection_time_ns

    def finish(self, call_start):
        self.execution_time_ms = round((perf_counter_ns() - call_start) / 1_000_000, 3)


def get_elevation_values(edge):
    """
    Zwraca podejście, zejście i zmianę wysokości dla kierunku krawędzi.

    Obsługuje również starsze dane, w których zapisano tylko część pól
    wysokościowych.
    """
    elevation_change = as_number(
        edge.get("elevation_change_m"),
        None,
    )
    elevation_gain = as_number(
        edge.get("elevation_gain_m"),
        None,
    )
    elevation_loss = as_number(
        edge.get("elevation_loss_m"),
        None,
    )

    if elevation_change is None:
        elevation_change = (
            (elevation_gain or 0.0)
            - (elevation_loss or 0.0)
        )

    if elevation_gain is None:
        elevation_gain = max(0.0, elevation_change)

    if elevation_loss is None:
        elevation_loss = max(0.0, -elevation_change)

    return elevation_gain, elevation_loss, elevation_change


def make_directional_edge(edge, start, end):
    """
    Zwraca dane krawędzi zgodne z rzeczywistym kierunkiem przejścia.

    Krawędzie w pliku mapy mają jeden zapisany kierunek.
    Przy dozwolonym przejściu odwrotnym podejście staje się zejściem,
    a podpisana zmiana wysokości zmienia znak.
    """
    directional_edge = dict(edge)

    original_start = edge.get("from")
    original_end = edge.get("to")
    elevation_gain, elevation_loss, elevation_change = (
        get_elevation_values(edge)
    )

    directional_edge["from"] = start
    directional_edge["to"] = end

    if start == original_start and end == original_end:
        directional_edge["elevation_gain_m"] = elevation_gain
        directional_edge["elevation_loss_m"] = elevation_loss
        directional_edge["elevation_change_m"] = elevation_change
        return directional_edge

    directional_edge["elevation_gain_m"] = elevation_loss
    directional_edge["elevation_loss_m"] = elevation_gain
    directional_edge["elevation_change_m"] = -elevation_change

    return directional_edge


# Kryteria, których koszt zależy tylko od danych odcinka. Koszt trudności
# zależy też od kosztu nieznanej skali SAC, który badanie zmienia w trakcie
# działania programu, więc jest liczony przy każdym przejściu.
PRECOMPUTED_CRITERIA = ("time", "distance", "elevation")


class GraphArc:
    """Skierowany łuk grafu z kosztami policzonymi raz, przy budowie grafu.

    Wartości są wynikiem tej samej funkcji ``edge_weight``, której algorytmy
    używały przy każdym przejściu, więc trasy i koszty się nie zmieniają.
    Obiekt ze ``__slots__`` zajmuje mniej pamięci niż słownik.
    """

    __slots__ = ("node", "edge", "time", "distance", "elevation")

    def __init__(self, node, edge):
        self.node = node
        self.edge = edge
        self.time = edge_weight(edge, "time")
        self.distance = edge_weight(edge, "distance")
        self.elevation = edge_weight(edge, "elevation")


def arc_weight_getter(criterion):
    """Zwraca funkcję ``łuk -> koszt`` dla kryterium (sprawdza je raz)."""
    validate_criterion(criterion)
    if criterion in PRECOMPUTED_CRITERIA:
        return attrgetter(criterion)
    return lambda arc: edge_weight(arc.edge, criterion)


def build_graph(edges):
    """Build the directed pedestrian graph using the shared access policy."""
    graph = {}
    for edge in edges:
        start, end = edge.get("from"), edge.get("to")
        if not start or not end:
            continue
        graph.setdefault(start, [])
        graph.setdefault(end, [])
        for direction in allowed_directions(edge):
            source, target = (start, end) if direction == 1 else (end, start)
            directional = make_directional_edge(edge, source, target)
            # Kierunek zgodny z zapisem zwykle daje identyczną kopię; wtedy
            # łuk wskazuje na oryginał, co przy ~190 tys. odcinków oszczędza
            # znaczną część pamięci serwera.
            graph[source].append(GraphArc(target, edge if directional == edge else directional))
    return graph


def main_network_node_ids(graph):
    """Węzły największej spójnej części grafu (połączenia liczone bez kierunku).

    Punkty na mapie przypisujemy tylko do tych węzłów, żeby nie trafiały do
    odciętych fragmentów, np. węzła budynku lub odcinka bez dozwolonego przejścia.
    """
    neighbours = {node: set() for node in graph}
    for source, arcs in graph.items():
        for arc in arcs:
            neighbours[source].add(arc.node)
            neighbours.setdefault(arc.node, set()).add(source)

    seen, largest = set(), set()
    for start in neighbours:
        if start in seen or not neighbours[start]:
            continue
        component, stack = {start}, [start]
        while stack:
            for neighbour in neighbours[stack.pop()]:
                if neighbour not in component:
                    component.add(neighbour)
                    stack.append(neighbour)
        seen |= component
        if len(component) > len(largest):
            largest = component
    return frozenset(largest)


def reconstruct_path(previous, end):
    """
    Odtwarza ścieżkę od punktu startowego do końcowego
    na podstawie słownika previous.
    """
    path = []
    current = end

    while current is not None:
        path.append(current)
        current = previous.get(current)

    path.reverse()
    return path


def build_edge_map(edges):
    """Index only legal directions, retaining the stored elevation orientation."""
    edge_map = {}
    for edge in edges:
        start, end = edge.get("from"), edge.get("to")
        if not start or not end:
            continue
        for direction in allowed_directions(edge):
            key = (start, end) if direction == 1 else (end, start)
            edge_map[key] = edge
    return edge_map


def _lat_lng(item):
    if not isinstance(item, dict):
        return None

    lat = as_number(item.get("lat", item.get("latitude")), None)
    lng = as_number(
        item.get("lng", item.get("lon", item.get("longitude"))),
        None,
    )

    if lat is None or lng is None:
        return None

    return lat, lng


def _point_to_segment_distance_m(point, segment_start, segment_end):
    """Przybliżona odległość punktu od krótkiego odcinka GPS w metrach."""
    point_lat, point_lng = point
    start_lat, start_lng = segment_start
    end_lat, end_lng = segment_end
    reference_lat = math.radians((point_lat + start_lat + end_lat) / 3.0)
    meters_per_degree_lat = 111_320.0
    meters_per_degree_lng = meters_per_degree_lat * math.cos(reference_lat)

    start_x = (start_lng - point_lng) * meters_per_degree_lng
    start_y = (start_lat - point_lat) * meters_per_degree_lat
    end_x = (end_lng - point_lng) * meters_per_degree_lng
    end_y = (end_lat - point_lat) * meters_per_degree_lat
    vector_x = end_x - start_x
    vector_y = end_y - start_y
    vector_length_squared = vector_x ** 2 + vector_y ** 2

    if vector_length_squared <= 1e-12:
        return math.hypot(start_x, start_y)

    projection = -(
        start_x * vector_x + start_y * vector_y
    ) / vector_length_squared
    projection = max(0.0, min(1.0, projection))
    nearest_x = start_x + projection * vector_x
    nearest_y = start_y + projection * vector_y
    return math.hypot(nearest_x, nearest_y)


def list_shelters_near_route(
    path,
    nodes,
    points,
    radius_m=SHELTER_ROUTE_RADIUS_M,
    node_lookup=None,
):
    """Zwraca unikalne schroniska w promieniu od polilinii węzłów trasy."""
    if not path or (not nodes and not node_lookup) or not points:
        return []

    point_items = points.values() if isinstance(points, dict) else points
    if node_lookup is None:
        node_items = nodes.values() if isinstance(nodes, dict) else nodes
        nodes_by_id = {
            node.get("id"): node
            for node in node_items
            if isinstance(node, dict) and node.get("id") is not None
        }
    else:
        nodes_by_id = node_lookup
    route_coordinates = [
        _lat_lng(nodes_by_id.get(node_id))
        for node_id in path
    ]
    route_coordinates = [
        coordinates
        for coordinates in route_coordinates
        if coordinates is not None
    ]

    if not route_coordinates:
        return []

    counted_shelters = {}

    for index, point in enumerate(point_items):
        if not isinstance(point, dict) or point.get("type") not in SHELTER_TYPES:
            continue

        shelter_id = point.get("id", f"shelter-{index}")
        shelter_coordinates = _lat_lng(point)

        if shelter_coordinates is None:
            continue

        if len(route_coordinates) == 1:
            distance = _point_to_segment_distance_m(
                shelter_coordinates,
                route_coordinates[0],
                route_coordinates[0],
            )
            if distance <= radius_m:
                counted_shelters[shelter_id] = {"id": shelter_id, "name": point.get("name", "")}
            continue

        if any(
            _point_to_segment_distance_m(
                shelter_coordinates,
                segment_start,
                segment_end,
            )
            <= radius_m
            for segment_start, segment_end in zip(
                route_coordinates,
                route_coordinates[1:],
            )
        ):
            counted_shelters[shelter_id] = {"id": shelter_id, "name": point.get("name", "")}

    return list(counted_shelters.values())


def count_shelters_near_route(path, nodes, points, radius_m=SHELTER_ROUTE_RADIUS_M, node_lookup=None):
    return len(list_shelters_near_route(path, nodes, points, radius_m, node_lookup))


def get_shelter_proximity_strength(
    node,
    points,
    radius_m=SHELTER_PREFERENCE_RADIUS_M,
):
    """Siła preferencji 0–1 według odległości w linii prostej od schroniska.

    Przy nakładających się promieniach wybieramy największą siłę preferencji,
    niezależnie od kolejności schronisk w danych.
    Interpolacja liniowa według części promienia: 0 → 1, 0.05 → 0.98,
    0.1 → 0.95, 0.25 → 0.3, 0.5 → 0.05, 1 → 0.
    """
    coordinates = _lat_lng(node)
    if coordinates is None or not points or radius_m <= 0:
        return 0.0

    node_coordinates = {"lat": coordinates[0], "lng": coordinates[1]}
    point_items = points.values() if isinstance(points, dict) else points

    strongest = 0.0
    for point in point_items:
        if not isinstance(point, dict) or point.get("type") not in SHELTER_TYPES:
            continue

        shelter_coordinates = _lat_lng(point)
        if shelter_coordinates is None:
            continue

        distance_m = 1000.0 * haversine_km(
            node_coordinates,
            {"lat": shelter_coordinates[0], "lng": shelter_coordinates[1]},
        )
        if distance_m < radius_m:
            distance_ratio = distance_m / radius_m
            control_points = (
                (0.0, 1.0), (0.05, 0.98), (0.1, 0.95),
                (0.25, 0.3), (0.5, 0.05), (1.0, 0.0),
            )
            for (start, start_strength), (end, end_strength) in zip(
                control_points, control_points[1:]
            ):
                if distance_ratio <= end:
                    fraction = (distance_ratio - start) / (end - start)
                    strongest = max(strongest, start_strength + fraction * (end_strength - start_strength))
                    break

    return strongest


def calculate_route_totals(
    path,
    edges,
    nodes=None,
    points=None,
    edge_map=None,
    node_lookup=None,
    *,
    round_values=True,
):
    """
    Liczy parametry końcowej trasy:
    dystans, czas, trudność i przewyższenie.

    Przewyższenie jest liczone zgodnie z rzeczywistym
    kierunkiem przechodzenia krawędzi.
    """
    edge_map = edge_map or build_edge_map(edges)

    total_distance = 0.0
    total_time = 0.0
    weighted_difficulty = known_difficulty_km = 0.0
    maximum_difficulty = None
    total_elevation_gain = 0.0
    total_elevation_loss = 0.0
    maximum_slope = 0.0
    slope_distance_sum = 0.0
    slope_distance = 0.0
    unknown_difficulty_km = unknown_access_km = seasonal_km = 0.0
    unknown_difficulty_edges = 0

    for index in range(len(path) - 1):
        start = path[index]
        end = path[index + 1]

        source_edge = edge_map.get((start, end))

        if source_edge is None:
            raise ValueError("Ścieżka zawiera niedostępny kierunek lub niepołączone węzły.")

        edge = make_directional_edge(
            source_edge,
            start,
            end,
        )

        distance = max(
            0.0,
            as_number(edge.get("distance_km"), 0),
        )
        difficulty = max(
            0.0,
            as_number(edge.get("difficulty"), 0),
        )

        if difficulty_is_known(edge):
            known_difficulty_km += distance
            weighted_difficulty += difficulty * distance
            maximum_difficulty = max(maximum_difficulty or 0, difficulty)
        else:
            unknown_difficulty_km += distance
            unknown_difficulty_edges += 1
        if edge.get("access_tags_known") is not True:
            unknown_access_km += distance
        if has_seasonal_restriction(edge):
            seasonal_km += distance
        total_distance += distance
        total_time += estimate_hiking_time_minutes(edge)
        slope = get_slope_percent(edge)
        maximum_slope = max(maximum_slope, slope)

        if distance > 0:
            slope_distance_sum += slope * distance
            slope_distance += distance

        total_elevation_gain += as_number(
            edge.get("elevation_gain_m"),
            0,
        )
        total_elevation_loss += as_number(
            edge.get("elevation_loss_m"),
            0,
        )

    average_difficulty = weighted_difficulty / known_difficulty_km if known_difficulty_km > 0 else None
    average_slope = (
        slope_distance_sum / slope_distance
        if slope_distance > 0
        else 0.0
    )
    shelters_count = count_shelters_near_route(
        path,
        nodes,
        points,
        node_lookup=node_lookup,
    )

    totals = {
        "distance_km": total_distance,
        "time_min": total_time,
        "difficulty": average_difficulty,
        "average_difficulty": average_difficulty,
        "max_difficulty": maximum_difficulty,
        "max_known_sac": maximum_difficulty,
        "elevation": total_elevation_gain,
        "elevation_gain": total_elevation_gain,
        "elevation_gain_m": total_elevation_gain,
        "elevation_loss_m": total_elevation_loss,
        "max_slope_percent": maximum_slope,
        "average_slope_percent": average_slope,
        "shelters_count": shelters_count,
        "difficulty_known": unknown_difficulty_edges == 0,
        "unknown_difficulty_edges": unknown_difficulty_edges,
        "unknown_difficulty_distance_km": unknown_difficulty_km,
        "unknown_difficulty_percent": 100 * unknown_difficulty_km / total_distance if total_distance else 0,
        "unknown_access_distance_km": round(unknown_access_km, 3),
        "unknown_access_percent": round(100 * unknown_access_km / total_distance, 1) if total_distance else 0,
        "seasonal_restriction_distance_km": round(seasonal_km, 3),
        "access_policy": ACCESS_POLICY,
    }
    return round_route_totals(totals) if round_values else totals


def round_route_totals(totals):
    """Preserve the presentation precision independently of route evaluation."""
    fields = (
        "distance_km", "time_min", "difficulty", "average_difficulty", "max_difficulty",
        "elevation", "elevation_gain", "elevation_gain_m", "elevation_loss_m",
        "max_slope_percent", "average_slope_percent",
    )
    return {
        **totals,
        **{key: round(totals[key], 2) if totals[key] is not None else None for key in fields},
        "unknown_difficulty_percent": round(totals["unknown_difficulty_percent"], 1),
    }


def calculate_route_weight(path, edges, criterion):
    """
    Liczy porównywalną wagę końcowej trasy,
    identycznie dla wszystkich algorytmów.
    """
    edge_map = build_edge_map(edges)
    total_weight = 0.0

    for index in range(len(path) - 1):
        start = path[index]
        end = path[index + 1]

        source_edge = edge_map.get((start, end))

        if source_edge is None:
            raise ValueError("Ścieżka zawiera niedostępny kierunek lub niepołączone węzły.")

        edge = make_directional_edge(
            source_edge,
            start,
            end,
        )

        total_weight += edge_weight(edge, criterion)

    return round(total_weight, 3)


def build_algorithm_result(
    algorithm,
    path,
    totals,
    metrics,
    criterion,
    route_weight,
    profile_evaluation=None,
    warnings=None,
    extra=None,
    raw_totals=None,
    raw_route_weight=None,
):
    """Buduje wspólny, kompatybilny kontrakt wyniku algorytmu."""
    metrics_data = (
        metrics.as_dict()
        if isinstance(metrics, SearchMetrics)
        else dict(metrics)
    )
    metrics_data["route_weight"] = round(route_weight, 3)

    route_warnings = list(warnings or [])
    if totals.get("unknown_difficulty_edges", 0):
        route_warnings.append(
            f"Nieznana trudność na {totals['unknown_difficulty_percent']:g}% trasy.")
    if totals.get("unknown_access_distance_km", 0):
        route_warnings.append("Dane części trasy nie zawierają informacji o ograniczeniach dostępu. "
                              "Dostępność tych odcinków nie została potwierdzona.")
    if totals.get("seasonal_restriction_distance_km", 0):
        route_warnings.append(
            f"{totals['seasonal_restriction_distance_km']:.1f} km trasy prowadzi odcinkami, które bywają "
            "okresowo zamykane (np. zimą). Przed wyjściem sprawdź aktualne warunki na szlaku "
            "w oficjalnych komunikatach TPN.")
    if profile_evaluation:
        profile_evaluation = {
            **profile_evaluation,
            "assessment_complete": totals.get("difficulty_known", False)
                and totals.get("unknown_access_distance_km", 0) == 0,
        }
    result = {
        "algorithm": algorithm,
        "path": path,
        "totals": totals,
        "metrics": metrics_data,
        "profile_evaluation": profile_evaluation or {},
        "warnings": list(dict.fromkeys(route_warnings)),
        "criterion": criterion,
        "route_weight": round(route_weight, 3),
        "trail_conditions_url": (TRAIL_CONDITIONS_URL
                                 if totals.get("seasonal_restriction_distance_km", 0) else None),
    }

    if raw_totals is not None:
        result["raw_totals"] = {
            **raw_totals,
            "route_weight": route_weight if raw_route_weight is None else raw_route_weight,
        }
    if extra:
        result.update(extra)

    return result
