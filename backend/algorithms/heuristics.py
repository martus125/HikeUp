import math

from algorithms.weights import DEFAULT_FLAT_SPEED_KMH, edge_weight, validate_criterion


def haversine_km(first_node, second_node):
    """
    Liczy odległość w linii prostej między dwoma punktami GPS.

    To nie jest gotowa trasa.
    Używana przez heurystyki A* i Greedy oraz preferencję bliskości schronisk.
    """
    lat1 = math.radians(float(first_node["lat"]))
    lng1 = math.radians(float(first_node["lng"]))
    lat2 = math.radians(float(second_node["lat"]))
    lng2 = math.radians(float(second_node["lng"]))

    dlat = lat2 - lat1
    dlng = lng2 - lng1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlng / 2) ** 2
    )

    return 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def build_node_map(nodes):
    """
    Tworzy słownik:
    id wierzchołka -> dane wierzchołka.

    Dzięki temu można szybko znaleźć współrzędne konkretnego węzła.
    """
    return {
        node.get("id"): node
        for node in nodes
        if node.get("id")
    }


# Margin in kilometres for distance evaluation and the triangle inequality.
ASTAR_DISTANCE_MARGIN_KM = 1e-8


def _unit_vector(node):
    if node is None:
        return None
    try:
        lat = float(node["lat"])
        lng = float(node["lng"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None

    if abs(lat) == 90:
        return (0.0, 0.0, math.copysign(1.0, lat))
    phi = math.radians(lat)
    lam = math.radians(180 if lng == -180 else lng)
    cos_phi = math.cos(phi)
    return (cos_phi * math.cos(lam), cos_phi * math.sin(lam), math.sin(phi))


def _great_circle_km(first, second):
    # Equivalent to Haversine in exact arithmetic, including near antipodes.
    opposite = tuple(-value for value in second)
    return 2 * 6371 * math.atan2(math.dist(first, second), math.dist(first, opposite))


def prepare_astar_heuristic(graph, nodes_by_id):
    """Prepare a shared geographic metric and safe scales for the legal arcs."""
    scales = {"distance": 1.0, "time": 60 / DEFAULT_FLAT_SPEED_KMH}
    vectors = {node_id: _unit_vector(nodes_by_id.get(node_id)) for node_id in graph}
    if any(vector is None for vector in vectors.values()):
        # Using zero only at invalid nodes could break consistency on incoming arcs.
        return {}, dict.fromkeys(scales, 0.0)

    for source, neighbors in graph.items():
        for neighbor in neighbors:
            target = neighbor["node"]
            distance = _great_circle_km(vectors[source], vectors[target])
            if distance == 0:
                continue
            upper_distance = distance + ASTAR_DISTANCE_MARGIN_KM
            for criterion, scale in scales.items():
                cost = edge_weight(neighbor["edge"], criterion)
                scales[criterion] = min(scale, cost / upper_distance)

    return vectors, {
        criterion: math.nextafter(scale, 0.0) for criterion, scale in scales.items()
    }


def heuristic(current_id, goal_id, vectors, criterion="time", scales=None):
    """Estimate the remaining cost using scales calibrated on the same graph."""
    validate_criterion(criterion)
    scale = scales.get(criterion, 0.0) if scales is not None else 0.0
    if not scale or current_id == goal_id:
        return 0.0
    return scale * _great_circle_km(vectors[current_id], vectors[goal_id])


def greedy_heuristic(current_id, goal_id, nodes_by_id):
    """Geograficzna heurystyka Greedy, niezależna od kryterium kosztu."""
    current = nodes_by_id.get(current_id)
    goal = nodes_by_id.get(goal_id)

    if not current or not goal:
        return 0.0

    return haversine_km(current, goal)
