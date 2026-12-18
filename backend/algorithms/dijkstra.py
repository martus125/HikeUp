import heapq
from time import perf_counter_ns

from algorithms.common import (
    SearchMetrics,
    arc_weight_getter,
    build_algorithm_result,
    build_graph,
    reconstruct_path,
    calculate_route_totals,
    round_route_totals,
)
from algorithms.weights import validate_criterion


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
    Algorytm Dijkstry wyznaczający trasę po grafie szlaków.

    Algorytm wybiera zawsze wierzchołek o najmniejszym aktualnym koszcie dojścia
    od punktu startowego.
    """
    call_start = perf_counter_ns()
    validate_criterion(criterion)
    prep_start = perf_counter_ns()

    graph = (
        routing_context.graph
        if routing_context is not None
        else build_graph(edges)
    )
    edge_map = (
        routing_context.edges_by_nodes
        if routing_context is not None
        else None
    )
    node_lookup = (
        routing_context.nodes_by_id
        if routing_context is not None
        else None
    )
    metrics = metrics if metrics is not None else SearchMetrics()

    selection_start = perf_counter_ns()
    metrics.graph_preparation_time_ns = selection_start - prep_start
    if start not in graph or end not in graph:
        metrics.finish_selection(selection_start, search_only=True)
        metrics.finish(call_start)
        return None

    infinity = float("inf")
    weight_of = arc_weight_getter(criterion)
    distances = {start: 0}
    previous = {start: None}
    queue = [(0, start)]
    metrics.queue_pushes += 1

    while queue:
        current_distance, current_node = heapq.heappop(queue)

        if current_distance > distances[current_node]:
            continue

        metrics.visited_nodes += 1

        if current_node == end:
            break

        for arc in graph[current_node]:
            metrics.analyzed_edges += 1

            neighbor = arc.node
            new_distance = current_distance + weight_of(arc)

            if new_distance < distances.get(neighbor, infinity):
                distances[neighbor] = new_distance
                previous[neighbor] = current_node

                heapq.heappush(queue, (new_distance, neighbor))
                metrics.queue_pushes += 1

    if end not in distances:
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
        node_lookup=node_lookup,
    )

    metrics.result_totals_time_ns = perf_counter_ns() - totals_start
    metrics.finish(call_start)

    return build_algorithm_result(
        algorithm="dijkstra",
        path=path,
        totals=round_route_totals(totals),
        raw_totals=totals,
        metrics=metrics,
        criterion=criterion,
        route_weight=distances[end],
    )
