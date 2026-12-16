# Przygotowanie danych mapy

Skrypty odtwarzają plik `backend/mapa/cala_mapa.json.gz` (graf szlaków, skompresowany gzip) i aktualizują
`backend/mapa/graph_nodes.json` (punkty na mapie). Aplikacja, testy i badania korzystają
z gotowych plików, więc skrypty uruchamia się tylko przy odświeżaniu danych.

Uruchamiaj z katalogu `backend/` w podanej kolejności:

| Krok | Polecenie | Wynik |
|---|---|---|
| 1 | `python data_pipeline/generate_full_map.py` | Pobiera ścieżki piesze z OpenStreetMap (Overpass API) i buduje graf. Przypisuje punktom z `graph_nodes.json` najbliższe węzły grafu. |
| 2 | `python data_pipeline/fill_elevations_from_api.py` | Uzupełnia wysokości węzłów z Open-Meteo Elevation API (Copernicus DEM, 90 m). Można uruchamiać wielokrotnie, zachowuje postęp. |
| 3 | `python data_pipeline/fill_edge_elevation_data.py` | Liczy podejścia, zejścia i nachylenie krawędzi w oknie 180 m wzdłuż drogi OSM. `--dry-run` pokazuje statystyki bez zapisu. |
| 4 | `python data_pipeline/enrich_access_data.py --fetch --apply` | Dodaje ograniczenia dostępu i kierunki z OSM. Zapisuje migawkę `mapa/osm_access_snapshot.json`; z istniejącej migawki: `--osm-file mapa/osm_access_snapshot.json --apply`. |
| 5 | `python data_pipeline/validate_routing_data.py` | Sprawdza spójność grafu i punktów, niczego nie zmienia. |

Kroki 1, 2 i 4 wymagają internetu. Krok 2 używa pakietu `requests`
(`pip install requests`); pozostałe skrypty korzystają tylko z biblioteki standardowej.

Listę punktów w `graph_nodes.json` przygotowano ręcznie (89 punktów zweryfikowanych
z przebiegiem oficjalnych szlaków TPN). Krok 1 zmienia w niej tylko przypisanie
`nearest_routing_node_id`.
