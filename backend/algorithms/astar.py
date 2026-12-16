import heapq
from time import perf_counter_ns

from algorithms.common import (
    SearchMetrics,
    build_algorithm_result,
    build_graph,
    reconstruct_path,
    calculate_route_totals,
    round_route_totals,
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
    *,
    metrics=None,
):
    """
    Algorytm A* wyznaczający trasę po grafie szlaków.

    A* różni się od Dijkstry tym, że oprócz aktualnego kosztu dojścia
    bierze pod uwagę heurystykę, czyli szacowany koszt dojścia do celu.
    """
    call_start = perf_counter_ns()
    validate_criterion(criterion)
    prep_start = perf_counter_ns()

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
    metrics = metrics if metrics is not None else SearchMetrics()

    if routing_context is not None:
        vectors, scales = routing_context.astar_vectors, routing_context.astar_scales
    elif start in graph and end in graph and criterion in {"distance", "time"}:
        vectors, scales = prepare_astar_heuristic(graph, nodes_by_id)
    else:
        vectors, scales = {}, {}

    selection_start = perf_counter_ns()
    metrics.graph_preparation_time_ns = selection_start - prep_start
    if start not in graph or end not in graph:
        metrics.finish_selection(selection_start, search_only=True)
        metrics.finish(call_start)
        return None

    infinity = float("inf")
    g_score = {start: 0}
    previous = {start: None}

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

            if new_g_score < g_score.get(neighbor, infinity):
                g_score[neighbor] = new_g_score
                previous[neighbor] = current_node

                h_score = heuristic(neighbor, end, vectors, criterion, scales)
                priority = new_g_score + h_score

                heapq.heappush(
                    queue,
                    (priority, new_g_score, neighbor),
                )
                metrics.queue_pushes += 1

    if end not in g_score:
        metrics.finish_selection(selection_start, search_only=True)
        metrics.finish(call_start)
        return None

    path = reconstruct_path(previous, end)
    metrics.finish_selection(selection_start, search_only=True)
    totals_start = perf_counter_ns()
    totals = calculate_route_totals(
        path,
        edges,
        nodes=nodes,
        points=points,
        round_values=False,
        edge_map=edge_map,
        node_lookup=nodes_by_id,
    )

    metrics.result_totals_time_ns = perf_counter_ns() - totals_start
    metrics.finish(call_start)

    return build_algorithm_result(
        algorithm="astar",
        path=path,
        totals=round_route_totals(totals),
        raw_totals=totals,
        metrics=metrics,
        criterion=criterion,
        route_weight=g_score[end],
    )
