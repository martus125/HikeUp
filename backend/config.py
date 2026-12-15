import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAP_DIR = os.path.join(BASE_DIR, "mapa")
POI_FILE = os.path.join(MAP_DIR, "graph_nodes.json")
FULL_MAP_FILE = os.path.join(MAP_DIR, "cala_mapa.json.gz")