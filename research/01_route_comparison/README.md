# Badanie I. Porównanie tras z Mapy.com

Wszystkie komendy uruchamiaj w PowerShell z katalogu głównego repozytorium. Zostaw scenariusz demonstracyjny na czas sprawdzenia instalacji.

## Wersja modelu

Historyczne przebiegi bez `settings.time_model_version` w manifeście powstały z poprzednią funkcją czasu (dystans i podejścia) i poprzednią polityką SAC. Zachowujemy je jako wyniki poprzedniego modelu. Nowe manifesty, CSV i JSON tras zapisują wersję czasu, próg stromego zejścia i parametr kosztu nieznanego SAC. CSV zawiera także maksymalny znany SAC oraz długość i procent trasy bez potwierdzonej trudności. Puste maksimum oznacza brak znanych wartości.

Domyślny parametr to `q=6`. W przyszłym badaniu wrażliwości ustaw `$env:HIKEUP_UNKNOWN_SAC_COST` na `2`, `4` lub `6` przed uruchomieniem nowego procesu. Zachowaj osobny manifest każdego przebiegu.

## 1. Przygotuj środowisko i wybierz punkty

```powershell
$py = ".venv_new/Scripts/python.exe"
& $py -m pip install -r research/requirements.txt
& $py -B research/scripts/find_poi.py "Zmarzła Przełęcz"
& $py -B research/scripts/find_poi.py "Zmarzłe Czuby"
notepad research/01_route_comparison/scenarios.csv
```

Dodaj jeden wiersz na przypadek. W `start_node_id` i `end_node_id` umieść **routing_node_id** z wyszukiwarki. POI i przypisany węzeł szlaku mogą mieć różne identyfikatory oraz położenie. `scenario_id` jest unikalny i zawiera małe litery ASCII, cyfry, `_` lub `-`. Do włączenia użyj `true`, do pominięcia `false`. Podaj nazwę lokalnego GPX w `reference_gpx_file`. Długość referencyjna z metadanych wyznacza ostateczną kategorię (≤5 km, >5–10 km, >10 km). Bez tej wartości kategoria z konfiguracji ma charakter wstępny i może być pusta.

## 2. Dodaj rzeczywisty plik odniesienia

Wyznacz trasę ręcznie w Mapy.com zgodnie z przyjętym trybem, kierunkiem i ewentualnymi waypointami. Zachowaj GPX i przepisz dostępne parametry z tej samej wersji trasy.

```powershell
Copy-Item -LiteralPath 'C:/sciezka/moj-przypadek.gpx' -Destination 'research/01_route_comparison/reference_gpx/moj-przypadek.gpx'
& $py -B research/scripts/export_gpx.py research/01_route_comparison/reference_gpx/moj-przypadek.gpx
notepad research/01_route_comparison/reference_metadata.csv
notepad research/01_route_comparison/scenarios.csv
```

W metadanych podaj to samo `scenario_id`, źródło, publiczny URL, datę (RRRR-MM-DD), tryb planowania i dostępne parametry z jednostkami wskazanymi w nagłówku. Usuń z URL prywatne identyfikatory i dane dostępu przed zapisaniem. Puste pole oznacza brak danych, a `0` jest pomiarem. Używaj kropki dziesiętnej i kodowania UTF-8. W uwagach zapisz źródło lub metodę każdego parametru ustalonego inaczej niż przez odczyt z Mapy.com. Współrzędne z metadanych służą dokumentacji. Kontrola końców wykorzystuje faktyczne punkty GPX i przypisane węzły HikeUp.

## 3. Uruchom jeden przypadek lub całą aktywną listę

```powershell
# Jeden przypadek, domyślnie dystans i czas
$run = & $py -B research/scripts/run_route_comparison.py --scenario demo-zmarzle

# Wszystkie aktywne przypadki, opcjonalnie także podejścia i trudność
$all = & $py -B research/scripts/run_route_comparison.py --criteria distance time elevation difficulty

# Inna tolerancja punktów końcowych podczas nowego przebiegu
# $run = & $py -B research/scripts/run_route_comparison.py --scenario moj-przypadek --endpoint-tolerance-m 75
```

Polecenie wypisuje bezwzględną ścieżkę nowego przebiegu. W przebiegu znajdziesz `manifest.json`, kopie konfiguracji i GPX w `inputs/`, `routes.csv` oraz JSON i GPX w `generated_routes/`. Dla nieudanej próby powstaje wiersz CSV i diagnostyczny JSON. Katalogi `generated_routes/`, `maps/` i `plots/` na poziomie badania są punktami organizacyjnymi. Właściwe artefakty są grupowane pod `results/<run_id>/`.

## 4. Porównaj geometrię i wygeneruj raporty

```powershell
& $py -B research/scripts/compare_geometry.py $run
& $py -B research/scripts/generate_reports.py $run
& $py -B research/scripts/generate_maps.py $run
Import-Csv (Join-Path $run 'routes.csv')
Import-Csv (Join-Path $run 'spatial_agreement.csv')
Import-Csv (Join-Path $run 'parameter_differences.csv')
Import-Csv (Join-Path $run 'summary.csv')
```

Zmień `$run` na `$all`, aby opracować całą serię. Otwórz `maps/` i `plots/` pod katalogiem przebiegu. Gdy brakuje referencji lub dostępnych obserwacji, odpowiednie mapy i wykresy nie powstaną. Wiersze z końcami do weryfikacji zachowują wyniki surowe, ale są wyłączane z podsumowań i wykresów. Po korekcie konfiguracji wykonaj nowy przebieg. Istniejące pliki są chronione przed nadpisaniem.

Jeśli dla konkretnego scenariusza potwierdzisz zgodność metody maksymalnego nachylenia z HikeUp, zapisz dowód w uwagach metadanych i użyj `compare_geometry.py $run --comparable-slope moj-przypadek` podczas pierwszego porównania w danym przebiegu. Bez potwierdzenia wartości zostaną pokazane z oznaczeniem `method_unverified` i bez wyliczania różnicy.

## 5. Sprawdź testy i przygotuj archiwum

```powershell
& $py -B -m pytest -p no:cacheprovider -q research/tests
& $py -B -m pytest -p no:cacheprovider -q backend/tests
```

Zachowaj cały katalog przebiegu wraz z manifestem, także jeśli dane są poza repozytorium. Wyniki w `results/` są lokalne i ignorowane przez Git. Czas wyboru jest pojedynczym pomiarem diagnostycznym. Planer referencyjny jest punktem porównania przebiegu i parametrów, a nie wzorcem optimum lub pomiarem terenu. Szczegóły metodyczne i wyniki walidacji zawiera [raport](../RESEARCH_TOOLS_VALIDATION.md).
