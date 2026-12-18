# Przygotowanie danych mapy

Skrypty odtwarzają plik `backend/mapa/cala_mapa.json.gz` (graf szlaków, skompresowany gzip) i aktualizują
`backend/mapa/graph_nodes.json` (punkty na mapie). Aplikacja, testy i badania korzystają
z gotowych plików, więc skrypty uruchamia się tylko przy odświeżaniu danych.

Uruchamiaj z katalogu `backend/` w podanej kolejności:

| Krok | Polecenie | Wynik |
|---|---|---|
| 1 | `python data_pipeline/generate_full_map.py` | Pobiera z OpenStreetMap (Overpass API) ścieżki, drogi lokalne i wszystkie odcinki znakowanych szlaków (relacje `route=hiking`), bez dróg głównych, i buduje graf. |
| 2 | `python data_pipeline/fill_elevations_from_dem.py` | Ustala wysokości wszystkich węzłów z modelu Copernicus GLO-90 (90 m). Pobiera dwa kafle (ok. 10 MB) z AWS Open Data do `mapa/cache/dem/` i odczytuje je lokalnie, bez limitów API. |
| 3 | `python data_pipeline/fill_edge_elevation_data.py` | Liczy podejścia, zejścia i nachylenie krawędzi w oknie 180 m wzdłuż drogi OSM. `--dry-run` pokazuje statystyki bez zapisu. |
| 4 | `python data_pipeline/enrich_access_data.py --fetch --apply` | Dodaje ograniczenia dostępu i kierunki z OSM. Zapisuje migawkę `mapa/osm_access_snapshot.json`; z istniejącej migawki: `--osm-file mapa/osm_access_snapshot.json --apply`. |
| 5 | `python data_pipeline/assign_points.py --apply` | Przypisuje punktom z `graph_nodes.json` najbliższy węzeł głównej (największej spójnej) sieci szlaków. Punkty dalej niż 100 m od sieci dostają `nearest_routing_node_id: null` i nie są pokazywane. Bez `--apply` tylko raport. |
| 6 | `python data_pipeline/validate_routing_data.py` | Sprawdza spójność grafu i przypisanie punktów, niczego nie zmienia. |

Kroki 1, 2 i 4 wymagają internetu. Krok 2 wymaga pakietów z `data_pipeline/requirements.txt`
(`pip install -r data_pipeline/requirements.txt`); pozostałe skrypty korzystają tylko z biblioteki standardowej.

Listę punktów w `graph_nodes.json` przygotowano ręcznie (punkty zweryfikowane
z przebiegiem oficjalnych szlaków TPN). Krok 5 zmienia w niej tylko pola
`nearest_routing_node_id` i `distance_to_trail_m`.
