"""Uzupełnia wysokości wszystkich węzłów z modelu terenu Copernicus GLO-90.

Kafle 1°x1° pobierane są z publicznego repozytorium AWS Open Data i zapisywane
w mapa/cache/dem/. Wysokość węzła to wartość komórki modelu, w której leży węzeł
(tak samo liczy ją Open-Meteo Elevation API, z którego korzystała poprzednia
wersja skryptu). Rozdzielczość modelu to 3" (ok. 90 m).

python data_pipeline/fill_elevations_from_dem.py
Wymaga pakietów z data_pipeline/requirements.txt.
"""
import math
from pathlib import Path
import sys
import urllib.request

import numpy as np
import tifffile

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
from config import FULL_MAP_FILE
from services.json_files import read_json, write_json

DEM_CACHE = BACKEND_DIR / "mapa" / "cache" / "dem"
DEM_URL = ("https://copernicus-dem-90m.s3.amazonaws.com/"
           "Copernicus_DSM_COG_30_{tile}_DEM/Copernicus_DSM_COG_30_{tile}_DEM.tif")
CELLS_PER_DEGREE = 1200  # 3 sekundy łuku


def tile_name(lat_floor, lng_floor):
    lat = f"{'N' if lat_floor >= 0 else 'S'}{abs(lat_floor):02d}_00"
    lng = f"{'E' if lng_floor >= 0 else 'W'}{abs(lng_floor):03d}_00"
    return f"{lat}_{lng}"


def load_tile(lat_floor, lng_floor):
    """Zwraca macierz wysokości kafla; pierwszy wiersz to północna krawędź."""
    name = tile_name(lat_floor, lng_floor)
    path = DEM_CACHE / f"{name}.tif"
    if not path.exists():
        DEM_CACHE.mkdir(parents=True, exist_ok=True)
        print(f"Pobieram kafel {name}...")
        urllib.request.urlretrieve(DEM_URL.format(tile=name), path)
    return tifffile.imread(path)


def sample_elevations(points, tile_loader=load_tile):
    """Wysokość komórki modelu dla każdego punktu (lat, lng)."""
    tiles = {}
    elevations = []
    for lat, lng in points:
        key = (math.floor(lat), math.floor(lng))
        if key not in tiles:
            tiles[key] = tile_loader(*key)
        tile = tiles[key]
        row = min(int((key[0] + 1 - lat) * CELLS_PER_DEGREE), tile.shape[0] - 1)
        column = min(int((lng - key[1]) * CELLS_PER_DEGREE), tile.shape[1] - 1)
        elevations.append(round(float(tile[row, column]), 1))
    return elevations


def main():
    map_file = Path(FULL_MAP_FILE)
    map_data = read_json(map_file)
    nodes = map_data["nodes"]
    elevations = sample_elevations([(node["lat"], node["lng"]) for node in nodes])
    changed = 0
    for node, elevation in zip(nodes, elevations):
        changed += node.get("elevation") != elevation
        node["elevation"] = elevation
    write_json(map_file, map_data)
    values = np.array(elevations)
    print(f"Węzły: {len(nodes)}, zmienione: {changed}, "
          f"wysokość {values.min():.0f}-{values.max():.0f} m n.p.m.")


if __name__ == "__main__":
    main()
