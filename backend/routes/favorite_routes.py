from math import fsum

from algorithms.common import make_directional_edge
from algorithms.weights import TIME_MODEL_VERSION, estimate_hiking_time_minutes
from auth import current_user_id, login_required
'''dodawanie trasy do ulubionych i pobieranie ulubionych tras'''
from flask import Blueprint, current_app, jsonify, request

from database import add_favorite_route, delete_favorite_route, get_favorite_routes
from validation import favorite_data, saved_path_exists
from services.routing_context import load_routing_context

favorites_bp = Blueprint("favorites", __name__, url_prefix="/api/favorites")


@favorites_bp.route("", methods=["POST"])
@login_required
def add_favorite():
    data = favorite_data(request.get_json() or {})
    context = load_routing_context()
    path = data["path"]
    saved_path_exists(path, context)
    node_ids = path["node_ids"]
    time_min = fsum(
        estimate_hiking_time_minutes(make_directional_edge(context.edges_by_nodes[a, b], a, b))
        for a, b in zip(node_ids, node_ids[1:])
    )
    path.update(time_min=round(time_min, 2), time_model_version=TIME_MODEL_VERSION)
    if "algorithm" in path:
        path["positions"] = [
            [context.nodes_by_id[node_id]["lat"], context.nodes_by_id[node_id]["lng"]]
            for node_id in path["node_ids"]
        ]
        path["elevation_gain_m"] = data["elevation_gain_m"]

    user_id = current_user_id()
    route_name = data.get("route_name")

    if not user_id or not route_name:
        return jsonify({"success": False, "message": "Brakuje danych użytkownika lub nazwy trasy."}), 400

    result = add_favorite_route(
        user_id=user_id,
        route_name=route_name,
        start_point_name=data.get("start_point_name"),
        end_point_name=data.get("end_point_name"),
        distance_km=data.get("distance_km"),
        time_min=round(time_min),
        elevation_gain_m=data.get("elevation_gain_m"),
        criterion=data.get("criterion"),
        path=data.get("path"),
    )

    if not result["success"]:
        return jsonify(result), 400

    return jsonify({**result, "path": path}), 201


@favorites_bp.route("", methods=["GET"])
@login_required
def get_favorites():
    user_id = current_user_id()
    result = get_favorite_routes(user_id)
    if not result["success"]:
        return jsonify(result), 400
    return jsonify(result)


@favorites_bp.route("/<int:favorite_id>", methods=["DELETE"])
@login_required
def delete_favorite(favorite_id):
    try:
        deleted = delete_favorite_route(current_user_id(), favorite_id)
    except Exception:
        current_app.logger.exception("Nie udało się usunąć ulubionej trasy")
        return jsonify(success=False, message="Nie udało się usunąć trasy. Spróbuj ponownie."), 500
    if not deleted:
        return jsonify(success=False, message="Nie znaleziono trasy w Twoich ulubionych."), 404
    return jsonify(success=True, message="Trasa została usunięta z ulubionych.")
