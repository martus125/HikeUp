"""Przypisuje punkty z graph_nodes.json do węzłów głównej sieci szlaków.

Punkt dostaje najbliższy węzeł największej spójnej części grafu pieszego.
Punkt odległy od tej sieci o więcej niż MAX_POI_SNAP_DISTANCE_M dostaje
nearest_routing_node_id = null i nie jest pokazywany w aplikacji.

python data_pipeline/assign_points.py           # raport bez zapisu
python data_pipeline/assign_points.py --apply   # zapis do graph_nodes.json
"""
import argparse
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
from algorithms.common import build_graph, main_network_node_ids
from config import FULL_MAP_FILE, POI_FILE
from services.json_files import read_json
from services.map_service import MAX_POI_SNAP_DISTANCE_M, distance_m


def assign_points(points, nodes, edges, max_distance_m=MAX_POI_SNAP_DISTANCE_M):
    """Uzupełnia punkty o nearest_routing_node_id i distance_to_trail_m."""
    network = main_network_node_ids(build_graph(edges))
    candidates = [node for node in nodes if node.get("id") in network]
    unreachable = []

    for point in points:
        nearest = min(candidates, key=lambda node: distance_m(point, node))
        distance = round(distance_m(point, nearest), 1)
        point["distance_to_trail_m"] = distance
        if distance <= max_distance_m:
            point["nearest_routing_node_id"] = nearest["id"]
        else:
            point["nearest_routing_node_id"] = None
            unreachable.append((point.get("name"), distance))

    return unreachable


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="zapisz wynik do graph_nodes.json")
    args = parser.parse_args()

    full_map = read_json(Path(FULL_MAP_FILE))
    poi_file = Path(POI_FILE)
    points = read_json(poi_file)["nodes"]

    unreachable = assign_points(points, full_map["nodes"], full_map["edges"])
    print(f"Punkty: {len(points)}, poza siecią szlaków (> {MAX_POI_SNAP_DISTANCE_M:g} m): "
          f"{len(unreachable)}")
    for name, distance in unreachable:
        print(f"  {name}: {distance:g} m")

    if args.apply:
        with poi_file.open("w", encoding="utf-8") as file:
            json.dump({"nodes": points}, file, ensure_ascii=False, indent=2)
            file.write("\n")
        print(f"Zapisano: {poi_file}")


if __name__ == "__main__":
    main()
