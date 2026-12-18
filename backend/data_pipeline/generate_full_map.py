import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from algorithms.access import ACCESS_KEYS
from config import FULL_MAP_FILE
from services.json_files import write_json

SAC_LEVELS = {
    "hiking": 1, "mountain_hiking": 2, "demanding_mountain_hiking": 3,
    "alpine_hiking": 4, "demanding_alpine_hiking": 5, "difficult_alpine_hiking": 6,
}


BASE_DIR = Path(__file__).resolve().parents[1]
MAP_DIR = BASE_DIR / "mapa"

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_ATTEMPTS = 4
MIN_EDGE_DISTANCE_KM = 0.0001
OVERPASS_RETRY_SECONDS = 60
# Ulice osiedlowe i dojazdowe (residential, service) trafiają do grafu tylko
# jako odcinki znakowanych szlaków; inaczej ulice Zakopanego i wsi zwiększają
# graf o ~20% bez wpływu na trasy w Tatrach.
PEDESTRIAN_HIGHWAYS = "path|footway|track|steps|pedestrian|bridleway|tertiary|unclassified"

# Obszar Tatr: south, west, north, east
BBOX = (49.15, 19.70, 49.36, 20.15)


def haversine_km(lat1, lng1, lat2, lng2):
    earth_radius_km = 6371

    lat1 = math.radians(lat1)
    lng1 = math.radians(lng1)
    lat2 = math.radians(lat2)
    lng2 = math.radians(lng2)

    dlat = lat2 - lat1
    dlng = lng2 - lng1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_km * c


def difficulty_from_sac_scale(sac_scale):
    # Brak danych nie oznacza automatycznie najłatwiejszego szlaku.
    return SAC_LEVELS.get(sac_scale, 2)


def fetch_osm_data():
    south, west, north, east = BBOX

    # Poza ścieżkami pobieramy drogi lokalne i wszystkie odcinki znakowanych szlaków, bo
    # dojścia prowadzą czasem asfaltem (Kuźnice - Kalatówki, Palenica - Morskie Oko).
    # Drogi główne pomijamy; dostęp pieszy ocenia algorithms/access.py.
    query = f"""
    [out:json][timeout:180];
    relation["route"="hiking"]({south},{west},{north},{east})->.trails;
    (
      way["highway"~"^({PEDESTRIAN_HIGHWAYS})$"]({south},{west},{north},{east});
      way["sac_scale"]({south},{west},{north},{east});
      way["highway"](r.trails)({south},{west},{north},{east});
    );
    (._;>;);
    out body;
    """

    data = urllib.parse.urlencode({"data": query}).encode("utf-8")

    request = urllib.request.Request(
        OVERPASS_URL,
        data=data,
        headers={
            "User-Agent": "HikeUp engineering project",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    for attempt in range(1, OVERPASS_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=240) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError) as error:
            if attempt == OVERPASS_ATTEMPTS:
                raise
            print(f"Overpass: {error}. Ponawiam za {OVERPASS_RETRY_SECONDS} s...")
            time.sleep(OVERPASS_RETRY_SECONDS)


def build_full_map(osm_data):
    osm_nodes = {}
    osm_ways = []

    for element in osm_data.get("elements", []):
        element_type = element.get("type")

        if element_type == "node":
            node_id = f"node/{element['id']}"
            osm_nodes[node_id] = {
                "id": node_id,
                "name": element.get("tags", {}).get("name", f"Punkt {element['id']}"),
                "type": "waypoint",
                "lat": element["lat"],
                "lng": element["lon"],
                "elevation": 0.0,
            }

        if element_type == "way":
            osm_ways.append(element)

    used_node_ids = set()
    edges = []
    seen_edges = set()

    for way in osm_ways:
        tags = way.get("tags", {})
        way_nodes = [f"node/{node_id}" for node_id in way.get("nodes", [])]

        difficulty = difficulty_from_sac_scale(tags.get("sac_scale"))
        trail_name = tags.get("name", "")
        osm_way_id = f"way/{way['id']}"

        for start_id, end_id in zip(way_nodes, way_nodes[1:]):
            if start_id not in osm_nodes or end_id not in osm_nodes:
                continue

            edge_key = tuple(sorted([start_id, end_id]))

            if edge_key in seen_edges:
                continue

            seen_edges.add(edge_key)
            used_node_ids.add(start_id)
            used_node_ids.add(end_id)

            start_node = osm_nodes[start_id]
            end_node = osm_nodes[end_id]

            distance_km = haversine_km(
                start_node["lat"],
                start_node["lng"],
                end_node["lat"],
                end_node["lng"],
            )

            edges.append(
                {
                    "from": start_id,
                    "to": end_id,
                    # Min. 0,1 m: węzły o niemal identycznych współrzędnych nie
                    # mogą dać krawędzi o zerowej długości.
                    "distance_km": round(max(distance_km, MIN_EDGE_DISTANCE_KM), 4),
                    "time_min": round(distance_km * 12, 2),
                    "elevation_gain_m": 0,
                    "difficulty": difficulty,
                    "difficulty_known": tags.get("sac_scale") in SAC_LEVELS,
                    "difficulty_source": "osm:sac_scale" if tags.get("sac_scale") in SAC_LEVELS else "default",
                    "sac_scale": tags.get("sac_scale"),
                    "access_tags_known": True,
                    "osm_direction": 1,
                    **{key: tags[key] for key in ACCESS_KEYS if key in tags},
                    "osm_way_id": osm_way_id,
                    "trail_name": trail_name,
                }
            )

    nodes = [osm_nodes[node_id] for node_id in sorted(used_node_ids)]

    return {
        "nodes": nodes,
        "edges": edges,
    }


def main():
    MAP_DIR.mkdir(parents=True, exist_ok=True)

    print("Pobieram dane z OpenStreetMap...")
    osm_data = fetch_osm_data()

    print("Buduję pełny graf szlaków...")
    full_map = build_full_map(osm_data)

    write_json(FULL_MAP_FILE, full_map)

    print(f"Zapisano: {FULL_MAP_FILE}")
    print(f"Liczba węzłów: {len(full_map['nodes'])}")
    print(f"Liczba krawędzi: {len(full_map['edges'])}")

    print("Gotowe.")


if __name__ == "__main__":
    main()
