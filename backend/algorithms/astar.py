import heapq
from time import perf_counter

from algorithms.common import (
    SearchMetrics,
    build_algorithm_result,
    build_graph,
    reconstruct_path,
    calculate_route_totals,
)
from algorithms.weights import edge_weight, validate_criterion
from algorithms.heuristics import build_node_map, heuristic, prepare_astar_heuristic


def calculate_route(
    nodes,
    edges,
    start,
    end,
    criterion="time",
    points=None,
    routing_context=None,
):
    """
    Algorytm A* wyznaczający trasę po grafie szlaków.

    A* różni się od Dijkstry tym, że oprócz aktualnego kosztu dojścia
    bierze pod uwagę heurystykę, czyli szacowany koszt dojścia do celu.
    """
    start_time = perf_counter()
    validate_criterion(criterion)

    graph = (
        routing_context.graph
        if routing_context is not None
        else build_graph(edges)
    )
    nodes_by_id = (
        routing_context.nodes_by_id
        if routing_context is not None
        else build_node_map(nodes)
    )
    edge_map = (
        routing_context.edges_by_nodes
        if routing_context is not None
        else None
    )
    metrics = SearchMetrics()

    if start not in graph or end not in graph:
        return None

    if routing_context is not None:
        vectors, scales = routing_context.astar_vectors, routing_context.astar_scales
    elif criterion in {"distance", "time"}:
        vectors, scales = prepare_astar_heuristic(graph, nodes_by_id)
    else:
        vectors, scales = {}, {}

    g_score = {
        node_id: float("inf")
        for node_id in graph
    }

    previous = {
        node_id: None
        for node_id in graph
    }

    g_score[start] = 0

    first_priority = heuristic(start, end, vectors, criterion, scales)
    queue = [(first_priority, 0.0, start)]
    metrics.queue_pushes += 1

    while queue:
        _, queued_g_score, current_node = heapq.heappop(queue)

        if queued_g_score > g_score[current_node]:
            continue

        metrics.visited_nodes += 1

        if current_node == end:
            break

        for neighbor_data in graph[current_node]:
            metrics.analyzed_edges += 1

            neighbor = neighbor_data["node"]
            edge = neighbor_data["edge"]

            new_g_score = queued_g_score + edge_weight(edge, criterion)

            if new_g_score < g_score[neighbor]:
                g_score[neighbor] = new_g_score
                previous[neighbor] = current_node

                h_score = heuristic(neighbor, end, vectors, criterion, scales)
                priority = new_g_score + h_score

                heapq.heappush(
                    queue,
                    (priority, new_g_score, neighbor),
                )
                metrics.queue_pushes += 1

    if g_score[end] == float("inf"):
        return None

    path = reconstruct_path(previous, end)
    totals = calculate_route_totals(
        path,
        edges,
        nodes=nodes,
        points=points,
        edge_map=edge_map,
        node_lookup=nodes_by_id,
    )

    metrics.execution_time_ms = round((perf_counter() - start_time) * 1000, 3)

    return build_algorithm_result(
        algorithm="astar",
        path=path,
        totals=totals,
        metrics=metrics,
        criterion=criterion,
        route_weight=g_score[end],
    )
