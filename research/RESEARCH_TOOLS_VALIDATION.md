# Walidacja narzędzi badawczych HikeUp

Stan zweryfikowany 9 grudnia 2026 r. na gałęzi `research/algorithm-benchmarks`, HEAD `c4c323b0d2ff3d7c756a80e9cb69341f493a091f`. Przy rozpoczęciu istniały lokalne usunięcia 66 plików pod `.codex-tmp/pdf-reader/`. Katalogi backendu i frontendu nie zgłaszały zmian przed ani po etapie. Przejrzano raporty o [A*](../backend/reports/ASTAR_HEURISTIC_VALIDATION.md), [Custom](../backend/reports/CUSTOM_PERSONALIZATION_VALIDATION.md), [metrykach](../backend/reports/BENCHMARK_METRICS_VALIDATION.md), [profilowaniu](../backend/reports/BENCHMARK_TIMING_VERIFICATION.md) i [optymalizacji](../backend/reports/SEARCH_INITIALIZATION_OPTIMIZATION.md). `RESEARCH_READINESS_AUDIT.md` nie było w lokalnym drzewie.

## Narzędzia i struktura

| Pliki | Rola |
|---|---|
| `README.md`, `01_route_comparison/README.md`, `requirements.txt`, `.gitignore` | Instrukcje PowerShell, zależności oraz reguły przechowywania lokalnych wyników. |
| `01_route_comparison/scenarios.csv`, `reference_metadata.csv` | Jeden aktywny przypadek demonstracyjny i szablon ręcznych metadanych. |
| `scripts/study.py`, `find_poi.py` | Walidacja CSV, nazwy kategorii, sumy kontrolne, wyszukiwanie POI i przypisanych węzłów. |
| `scripts/run_route_comparison.py` | Wspólny kontekst, wyznaczanie tras, weryfikacja wag, manifest i eksport. |
| `scripts/export_gpx.py`, `compare_geometry.py` | GPX, kontrola punktów końcowych, porównania parametrów i geometria korytarza. |
| `scripts/generate_maps.py`, `generate_reports.py` | Mapy offline i wykresy PNG w 300 DPI oraz zbiorcze statystyki. |
| `tests/conftest.py`, `tests/test_research_tools.py` | Niezależne przypadki syntetyczne i kontrola całego przepływu. |
| `01_route_comparison/reference_gpx/`, `generated_routes/`, `results/`, `plots/`, `maps/` | Katalog wejść i katalogi organizacyjne z `.gitkeep`. Każdy przebieg utrzymuje własne artefakty w `results/<run_id>/`. |
| `02_personalization/`, `03_performance/`, `04_api_tests/` | Katalogi przyszłych etapów z `.gitkeep`. |

Bezpośrednie zależności to gpxpy 1.6.2, Shapely 2.1.2, PyProj 3.7.2, Matplotlib 3.10.8 i pytest 9.1.1. Użyto Pythona 3.12.9 z `.venv_new/Scripts/python.exe`. Biblioteki natywne zgłosiły GEOS 3.13.1 oraz PROJ 9.5.1. Manifest zapisuje też wersje zainstalowanych zależności przechodnich.

## Wyznaczanie tras i miary

`run_study` w `scripts/run_route_comparison.py` wywołuje `load_routing_context` raz, a następnie używa tego samego obiektu we wszystkich obliczeniach. Domyślne kryteria to `distance` i `time`. Jawny wybór pozwala dodać `elevation` i `difficulty`. Custom działa w trybie ogólnym, bez preferencji schronisk i bez przekazanego wyniku Dijkstry. Skrypt nie uruchamia serwera, uwierzytelniania ani dostępu do bazy. `SearchMetrics` zachowuje liczniki także wtedy, gdy wynik algorytmu jest `None`. Błędne ID, brak połączenia i problemy z geometrią są osobnymi statusami.

`routes.csv` i przypisany JSON zawierają surowe miary. Dystans grafowy jest sumą długości łuków w km. Czas HikeUp jest estymatą w minutach. Podejścia i zejścia są sumami kierunkowymi w metrach, nachylenie jest w procentach, a trudność pochodzi z klas krawędzi. Koszt jest surową wagą dla wybranego kryterium. Udział odcinków o niepotwierdzonej trudności jest liczony według długości. Liczniki dotyczą prawidłowych pobrań z kolejki, przejrzanych skierowanych łuków i operacji dodania do kolejki. `route_selection_time_ns` mierzy wybór ścieżki, a `execution_time_ms` jest wcześniejszą, szerszą miarą. Są to pojedyncze obserwacje pomocnicze. Definicje z backendu zachowano.

`route_geometry` wybiera wyłącznie legalny skierowany łuk i weryfikuje sumę wag przez `math.fsum`. Używa istniejącego `extract_edge_geometry`, odwraca przebieg odpowiednio do kierunku i zachowuje punkty wewnętrzne. Przy braku geometrii krawędzi używa współrzędnych jej końców. Zachowuje dostępne wysokości węzłów i geometrii bez interpolowania braków. GPX operuje na atrybutach `lat`, `lon` i opcjonalnym `ele`. Nie dodaje znaczników czasu. Potencjalnie niejednoznaczne łuki równoległe zwracają diagnostykę geometrii, ponieważ algorytmy przechowują ID węzłów bez ID użytego łuku.

## Referencja i wzory

`read_gpx` zachowuje kolejność tracków i segmentów oraz wybiera route, gdy plik nie zawiera punktów track. Kolejne punkty o tej samej pozycji mają zerowy wkład w długość. Odcinki między rozłącznymi segmentami nie są dodawane. Brak lub błąd wysokości pozostawia wartość pustą. Błędne współrzędne dyskwalifikują GPX zamiast łączyć geometrię przez niepoprawne miejsca. `endpoint_comparison` mierzy odległości geodezyjne między końcami GPX i przypisanymi węzłami HikeUp w WGS84. Przekroczenie 50 m na dowolnym końcu (lub ustawionej tolerancji) wymaga weryfikacji. Kierunku GPX nie odwraca się automatycznie.

Dla HikeUp H i ręcznie przepisanej wartości referencyjnej R skrypt liczy Δ = H−R, |Δ|, Δ% = 100·Δ/R i |Δ%|. Brak H lub R daje pustą różnicę. Przy R=0 można podać różnicę bezwzględną i ze znakiem, a proporcje pozostają puste. Pochodzenie ręcznej wartości jest zapisane w osobnych kolumnach. Długość geometryczna GPX znajduje się w osobnym polu wyników korytarzowych. Skrypt nie wyprowadza z GPX przewidywanego czasu, sum wysokości ani nachylenia. Różnice czasu i wysokości należy interpretować jako różnice estymat lub podsumowań obu planerów, z udokumentowanym źródłem i metodą. Maksymalne nachylenie wymaga osobnego potwierdzenia porównywalności dla scenariusza przez `--comparable-slope`, ponieważ wynik HikeUp zależy od zastosowanego wygładzania danych wysokościowych.

`project_segments` w `scripts/compare_geometry.py` używa transformacji EPSG:4326 → EPSG:2180 z `always_xy=True`, więc funkcja dostaje najpierw lon, potem lat. Dla promienia r ∈ {25, 50, 100} m wokół R powstaje Bᵣ(R). Główny promień to 50 m po każdej stronie. Długość całkowita H to suma długości kolejnych odcinków jego segmentów. Długość wewnątrz bufora to suma długości ich przecięć z Bᵣ(R). Długość poza buforem to różnica tych dwóch wartości. Zgodność wynosi 100·L_wewnątrz/L_H, a odwrotna zgodność zamienia H i R. Przecięcie jest wykonywane dla pojedynczych odcinków, więc ponowne przejście liczy się ponownie. Dla zerowej długości mianownika udziały pozostają puste. Bufor jest aproksymowany 32 odcinkami na ćwiartkę koła. EPSG:2180 jest wykorzystywany dla obszaru badań w Polsce.

`generate_reports` zapisuje średnią, medianę, minimum, maksimum i n według algorytmu, kryterium i kategorii. Zestawienia odrzucają brakujące wartości i przypadki bez potwierdzonych końców, zachowując je w CSV źródłowych. Wykresy korzystają z punktów, a przy co najmniej pięciu ważnych obserwacjach danej grupy z wykresu pudełkowego. `generate_maps` rysuje obie trasy, korytarz 50 m, fragmenty zewnętrzne, końce, legendę i skalę na osi metrycznej. Wyniki są opisowe, a n może różnić się między miarami.

## Powtarzalność

Każdy przebieg ma unikalny identyfikator i rozdzielone pliki. Manifest zawiera datę z offsetem, commit, stan dirty i ścieżki zmian, wersje zależności, skróty danych grafu, kodu narzędzi i trasowania, konfiguracji i wykorzystanych GPX. Zawiera też kolejność wywołań, kryteria, flagi Custom, bufory i tolerancję. Do katalogu wejść kopiowane są wejściowe CSV i użyte pliki GPX. Przy porównaniu weryfikowana jest integralność kopii GPX. Odstępstwa dotyczące porównywalności nachylenia są rejestrowane w `comparison_settings.json`. Wyniki zapisywane są w trybie wyłącznego tworzenia.

## Wyniki walidacji

| Polecenie | Wynik |
|---|---|
| `.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q research/tests` | **25 testów zaliczonych**, 6,33 s. |
| `.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests` | **291 testów i 48 podtestów zaliczonych**, 1,93 s. |
| Uruchomienie obu zestawów razem | **316 testów i 48 podtestów zaliczonych**, 7,67 s. |

W testach syntetycznych potwierdzono m.in. pokrycie 100%, 0% oraz 60% do 100% w kierunku odwrotnym. Przypadek powrotów zachował 300 m drogi mimo pokrywania się fragmentów. Dwusegmentowa referencja o długości 20 m w znanym przykładzie z buforem 5 m pokryła 30 m ze 100 m badanej trasy, bez sztucznego połączenia odległych części. Test przepływu potwierdził 8 map, 10 wykresów PNG, kompletne CSV, JSON i GPX, diagnostykę braku połączenia i nieznanego węzła oraz ochronę przed nadpisaniem. Dane były oznaczone jako syntetyczne i użyte w izolowanym katalogu testu.

### Demonstracja na grafie HikeUp

Końce scenariusza `demo-zmarzle` to Zmarzłe Czuby (`node/8709973240`) i Zmarzła Przełęcz (`node/460928132`). Dijkstra potwierdziła osiągalność w obu kierunkach. Dystanse grafowe wyniosły 0,2492 km zgodnie z kierunkiem scenariusza i 2,494 km odwrotnie. W demonstracji wszystkie 8 kombinacji algorytm–kryterium zakończyło się statusem `ok`, z tą samą ścieżką 26 węzłów, dystansem 0,2492 km i czasem 3,4444 min w kierunku scenariusza. Ponownie odczytano wszystkie 8 wygenerowanych GPX i sprawdzono dokładną zgodność ich współrzędnych z odpowiadającym JSON.

W lokalnym [katalogu demonstracji](01_route_comparison/results/20261209T153647-233e7864/) znajdują się:

- [`manifest.json`](01_route_comparison/results/20261209T153647-233e7864/manifest.json) oraz zarchiwizowane wejściowe CSV.
- [`routes.csv`](01_route_comparison/results/20261209T153647-233e7864/routes.csv), osiem GPX i osiem JSON pod `generated_routes/`.
- [`spatial_agreement.csv`](01_route_comparison/results/20261209T153647-233e7864/spatial_agreement.csv) z 24 wierszami `reference_missing`.
- `parameter_differences.csv` z 40 wierszami, `summary.csv` z 182 wierszami bez dostępnych obserwacji i `comparison_settings.json`.

Demonstracja nie ma rzeczywistej referencji, dlatego nie wygenerowała map porównawczych ani wykresów. Pierwsze próbne uruchomienie zachowano jako osobny katalog lokalny. Żaden wynik nie został nadpisany.

## Gotowość

Narzędzia są gotowe do pilotażu z własnym rzeczywistym plikiem GPX po wprowadzeniu scenariusza i metadanych. Walidacja korytarza oraz map opiera się na przypadkach syntetycznych. Właściwe porównanie wymaga dostarczenia GPX z Mapy.com, sprawdzenia kierunku i punktów przypięcia oraz ustalenia porównywalności estymat. Nie dobierano ostatecznych 12 par. Wynik referencyjny jest przebiegiem wskazanym przez planer, a nie potwierdzonym optimum lub pomiarem warunków na szlaku.
