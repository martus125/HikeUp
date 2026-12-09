# Walidacja metryk badawczych HikeUp

## Stan początkowy

Gałąź `research/algorithm-benchmarks`, HEAD `379d8e6991249a2a335e15182409a3d44a5cd991`. Na początku `git status --porcelain` pokazał 66 istniejących usunięć w `.codex-tmp/pdf-reader/`; backend nie zgłaszał zmian. Raporty [A*](ASTAR_HEURISTIC_VALIDATION.md) i [Custom](CUSTOM_PERSONALIZATION_VALIDATION.md) potwierdzają zakres zmian wcześniejszych etapów. `RESEARCH_READINESS_AUDIT.md` nie było w lokalnym drzewie.

Przed zmianą `execution_time_ms` obejmował przygotowanie lokalnych struktur, wyszukiwanie i statystyki. Przy użyciu `RoutingContext` przygotowanie współdzielonego grafu znajdowało się poza tym zegarem. W Custom pomiar obejmował też generowanie i ocenę kandydatów, ale mógł pominąć wyszukiwanie Dijkstry przekazane z API. Flaga ponownego użycia była dostępna w wyniku ogólnym, a wieloetapowe API sumowało tylko pola podstawowe. Zwrócenie `None` pozbawiało wywołującego wyniku pomiaru. Wyjściowe parametry trasy i koszt były zaokrąglone na użytek API. Miejsca implementacji to `backend/algorithms/common.py` (`SearchMetrics`, `calculate_route_totals`, `build_algorithm_result`), cztery `calculate_route` oraz `backend/routes/map_routes.py` (`route`, `combine_route_legs`, `build_single_route_response`).

## Definicje metryk

| Pole | Definicja i jednostka |
|---|---|
| `route_selection_time_ns` | Główna miara w ns z monotonicznego `perf_counter_ns`. Od zakończenia przygotowania struktur do wyznaczenia i wyboru wynikowej ścieżki lub stwierdzenia niepowodzenia. Obejmuje rekonstrukcję ścieżki i obliczenia niezbędne do jej wyboru. |
| `search_time_ns` | Dla Dijkstry, A* i Greedy równe głównej mierze. W Custom suma czasów wewnętrznych wywołań `search`, od przygotowania funkcji wagi/filtra do rekonstrukcji ścieżki. Obejmuje nieudane próby. |
| `graph_preparation_time_ns` | Osobny czas pobrania indeksów ze współdzielonego kontekstu lub ich lokalnego przygotowania. W A* bez kontekstu obejmuje też kalibrację heurystyki tam, gdzie jest używana. |
| `result_totals_time_ns` | Zbieranie statystyk dopiero po wyborze ścieżki. Dla personalizowanego Custom wynosi zero, ponieważ potrzebne statystyki są wcześniej wyliczane w puli. |
| `candidate_totals_time_ns` | W Custom tylko czas obliczania statystyk na potrzeby wyboru przy braku wpisu w pamięci wyników. Jest częścią głównego czasu. Różnica `route_selection_time_ns − search_time_ns − candidate_totals_time_ns` obejmuje m.in. ocenę limitów, ranking i przygotowanie preferencji oraz narzut instrumentacji. |
| `execution_time_ms` | Zgodne z dotychczasowym API pole szerokiego pomiaru w ms z trzema miejscami. Obejmuje przygotowanie lokalne, pracę algorytmu i zbieranie wyniku przed jego opakowaniem. Główna statystyka pilotażu korzysta z ns. |
| `visited_nodes` | Każde aktualne pobranie z kolejki po odrzuceniu nieaktualnych wpisów, łącznie z celem. A* może policzyć ten sam węzeł ponownie po rzeczywistej poprawie g. Greedy zachowuje własną kontrolę wcześniej odwiedzonych. Nie prowadzimy dodatkowego zbioru unikalnych węzłów dla pomiaru. |
| `analyzed_edges` | Każdy skierowany łuk obejrzany przy skanowaniu sąsiedztwa, także odrzucony filtrem Custom. Po pobraniu celu pętla kończy się przed skanowaniem jego łuków. |
| `queue_pushes` | Każde włożenie wpisu do kolejki, w tym start i ponowne włożenie po poprawie kosztu. Wpis może stać się nieaktualny i wtedy sam fakt jego późniejszego pobrania nie zwiększa `visited_nodes`. |
| `api_response_preparation_time_ns` | Osobny czas przygotowania wariantu po wyszukaniu etapów, łącznie z ponowną oceną po złożeniu etapów, geometrią i listami schronisk. Mierzony przed finalnym `jsonify`, poza komunikacją sieciową. |
| `preprocessing_metrics.routing_context_load_ms` | Istniejący pomiar API wywołania `load_routing_context` wraz z flagą cache. Wczytanie, przygotowanie grafu i kalibracja ze wspólnym kontekstem pozostają poza głównym czasem. |

W `backend/algorithms/dijkstra.py`, `astar.py` i `greedy.py` główny zegar zatrzymuje się po `reconstruct_path`, przed `calculate_route_totals`. Dla znanego węzła i startu równego celowi wyszukiwanie liczy jedno pobranie, jedno dodanie i zero łuków. W `backend/algorithms/custom.py` licznik wspólny dla `_search_graph` sumuje kolejkę i łuki wszystkich wywołań, nawet jeśli ich wyniki zostały odrzucone. Zegar wyboru obejmuje wszystkie próby wraz z oceną i kończy się przed sporządzeniem rozszerzonej diagnostyki wyniku. W trybie ogólnym statystyki końcowe są poza głównym zegarem. Odczyt profilu i rozwiązywanie wejściowych POI w `map_routes.route`, operacje DB i komunikacja HTTP pozostają poza główną miarą.

Python przyjmuje nazwany parametr `metrics=SearchMetrics()`. Przekazany obiekt jest przeznaczony dla jednego wywołania i pozostaje dostępny także przy `None`; brak punktu w grafie daje zero operacji kolejki, a nieosiągalny znany cel zachowuje pracę wykonaną przed wyczerpaniem kolejki. API zachowuje dotychczasowe sygnalizowanie braku trasy. W trasie wieloetapowej `combine_route_legs` sumuje czasy i liczniki etapów. Liczebności unikalne są unikalne w każdym etapie osobno; ich suma nie deduplikuje tras między etapami.

## Custom i dwa warianty pomiaru

| Pole w metrykach Custom | Definicja |
|---|---|
| `internal_searches`, `internal_searches_succeeded`, `internal_searches_failed` | Próby `search`, podział według uzyskania ścieżki we wskazanym kierunku. Obie nogi próby schroniskowej liczą się indywidualnie. Wykorzystana referencja z zewnątrz nie zwiększa tych pól. |
| `candidates_generated` | Kandydaci standardowi przed deduplikacją plus kompletne warianty schroniskowe, również odrzucone. Ścieżka podstawowa już odwiedzająca schronisko pozostaje istniejącym kandydatem. |
| `candidates_unique` | Liczba różnych pełnych sekwencji węzłów we wszystkich powyższych kandydatach. Pomiar deduplikuje także ścieżki schroniskowe bez zmiany ich rankingu. |
| `candidates_eligible` | Różne sekwencje spełniające twarde limity i maksymalny objazd, a dla nowego wariantu schroniskowego także jego dodatkowe warunki. W trybie ogólnym kandydat jest jeden, lecz ten licznik wynosi zero, bo nie ma oceny profilu. |
| `shelter_attempts` | Liczba węzłów schronisk, dla których uruchomiono dwie nogi. Dotychczasowe przejście przez węzeł bez nowych wyszukiwań nie jest nową próbą. |
| `selected_candidate_sources` | Etykiety źródeł wybranej sekwencji. Wariant ogólny to `dijkstra_baseline`. API wieloetapowe ma `selected_candidate_sources_by_leg`. |
| `baseline_reused` | Faktyczne przyjęcie istniejącej trasy po weryfikacji kryterium, końców, legalnych łuków i tożsamości kontekstu. API wieloetapowe podaje także `baseline_reused_by_leg`; flaga główna znaczy „co najmniej jeden etap”. |
| `baseline_search_time_ns` | W trybie własnym czas pierwszego wyszukiwania Custom. Przy reuse jest to `route_selection_time_ns` z wyniku Dijkstry. Bez pomiaru w dostarczonym wyniku wartość wynosi null. |
| `additional_selection_time_ns` | Koszt wyboru Custom po odjęciu własnego pierwszego wyszukiwania; przy reuse równy całemu lokalnemu `route_selection_time_ns` Custom. Obejmuje także koszt obsługi referencji. |

**Wariant A** uruchamia każdy algorytm samodzielnie ze wspólnym `RoutingContext`. Nie przekazuje się `baseline_route`, a pomiar główny Custom obejmuje jego własną bazę. To wariant pilotażu i planowanego badania porównawczego. **Wariant B** jest testowany na poziomie API i w testach jednostkowych. Dijkstra mierzy własny wybór, a Custom otrzymuje jego wynik i mierzy własną dodatkową pracę. Jeśli potrzeba łącznego kosztu od zera, sumuje się odnotowaną bazę i dodatkowy czas raz. Przy analizie całego żądania, które już zliczyło pomiar Dijkstry, do sumy dodaje się tylko lokalny koszt Custom. Liczniki Custom w B dotyczą wyłącznie jego pracy. Porównania zbiorcze A i B wymagają osobnych grup.

## Precyzja i weryfikacja kosztu

`calculate_route_totals(round_values=False)` i `build_algorithm_result` w `backend/algorithms/common.py` dostarczają `raw_totals` z dystansem [km], czasem [min], podejściami i zejściami [m], nachyleniem maksymalnym i średnim [%], trudnością średnią i maksymalną, kosztem wybranego kryterium oraz udziałem długości ze statusem niepotwierdzonej trudności [%]. „Surowy” oznacza przed zaokrągleniem prezentacyjnym; dokładność nadal zależy od danych każdej krawędzi i float. Pola zgodności, `totals`, `metrics.route_weight` i `route_weight` zachowują dotychczasowy format. Dla etapów surowy koszt to suma kosztów przed zaokrągleniem, a starsze pole zachowuje sumowanie zaokrąglonych etapów.

`make_directional_edge` odwraca sumy podejścia i zejścia tam, gdzie kierunek jest przeciwny do zapisu. W pilotażu każdy kolejny łuk ścieżki sprawdzono w skierowanym indeksie i przeliczono `edge_weight` z kierunkowymi parametrami. `math.fsum` zweryfikował koszt niezależnie od akumulacji algorytmu z tolerancją bezwzględną 10⁻¹⁰. Warunek jednoznacznego odtworzenia w tym teście spełnia bieżąca migawka bez równoległych legalnych par węzłów. W grafie z równoległymi łukami wspólna rekonstrukcja tylko po ID węzłów może przypisać do statystyk inny łuk niż użyty w relaksacji. Badanie takiej migawki wymaga osobnego sprawdzenia identyfikacji krawędzi.

## Środowisko

| Parametr | Odczyt |
|---|---|
| Procesor | 12th Gen Intel Core i7-1270P, 12 rdzeni fizycznych i 16 procesorów logicznych |
| RAM widoczny dla systemu | 34 010 619 904 B, ok. 31,67 GiB |
| System | Windows, kompilacja 26300.10075, DisplayVersion 26H2. Python rozpoznaje Windows 11; pole rejestru ProductName zwróciło Windows 10 Pro. |
| Tryb zasilania | Zrównoważony, GUID `381b4222-f694-41f0-9685-ff5bb260df2e` |
| Python | 3.12.9, `.venv_new/Scripts/python.exe` |

Dostęp do CIM był odmówiony. Model odczytano z rejestru, rdzenie z Windows `GetLogicalProcessorInformationEx`, RAM z `GlobalMemoryStatusEx`, zasilanie z `powercfg /getactivescheme`. Pakiety z `pip list`: blinker 1.9.0, click 8.3.3, colorama 0.4.6, Flask 3.1.3, flask-cors 6.0.2, gunicorn 23.0.0, iniconfig 2.3.1, itsdangerous 2.2.0, Jinja2 3.1.6, MarkupSafe 3.0.3, packaging 26.3, pip 26.3, pluggy 1.7.0, psycopg2-binary 2.9.12, Pygments 2.21.0, pytest 9.1.1, python-dotenv 1.2.2, Werkzeug 3.1.8.

| Plik w `backend/mapa` | SHA-256 |
|---|---|
| `cala_mapa.json` | `55e823b1b3eefe13066b93c8c095b287a79e0190e75128f3c352bbfaab96c402` |
| `graph_nodes.json` | `6956a1989c35988cca469e4dd310de7f60d76ff04a33e2f461186011fa119306` |
| `osm_access_snapshot.json` | `72be7ca991f6c669b31d93edd97e6f94bda4f0f44ae491383e5f92ebf1b4e33a` |

## Testy automatyczne

Polecenie `.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests`. Przed zmianami **274 testy i 48 podtestów** zaliczonych (1,56 s). Po zmianach **291 testów i 48 podtestów** zaliczonych (1,27 s). Nowy plik `backend/tests/test_benchmark_metrics.py` pokrywa skierowany graf, brak ścieżki i brak węzła, cel równy startowi, stary wpis w kopcu, ponowne rozwinięcie A* na kontrolowanej heurystyce, nieudany etap schroniskowy, odrzuconego kandydata, łuk odrzucony przez lokalny filtr, wariant bazowy i profilowy z reuse i bez reuse, pomiar całego żądania wieloetapowego i surowe wartości zgodne z kierunkiem. Testy nie opierają się na spodziewanym czasie w ms. Testy API korzystają z izolowanych fixture.

## Pilotaż diagnostyczny

Trzy pary węzłów pochodzą z wcześniejszej próby A*. Ich dystanse referencyjne dla doboru to 0,24920, 4,50450 i 15,99710 km. Pilotaż uruchomiono przez bezpośrednie wywołania z jednym współdzielonym kontekstem w pojedynczym procesie Pythona.

| Przypadek CSV | Start | Cel |
|---|---|---|
| short | node/8709973240 | node/460928132 |
| medium | node/460928364 | node/3653329333 |
| long | node/1103336431 | node/11134971931 |

Dla każdej pary i kryterium `distance` lub `time` bazowy porządek to Dijkstra, A*, Greedy, Custom bez profilu i Custom Intermediate. Funkcja `get_limits("intermediate")` dostarczała profilu bez własnych limitów i bez preferencji schronisk. Trzy rundy rozgrzewające przesuwały listę cyklicznie o 2, 3 i 4 pozycje w lewo. Dziesięć mierzonych rund przesuwało ją kolejno o 0, 1, 2, 3, 4 i ponownie 0, 1, 2, 3, 4. Każdy algorytm wystąpił w każdej pozycji dokładnie dwa razy w pomiarze każdego scenariusza.

W tabeli czas to `route_selection_time_ns` przeliczony na ms. SD oznacza odchylenie standardowe próby. Liczniki podano jako **węzły / łuki / dodania**. Metryki Custom podano jako **wyszukiwania / sukcesy / porażki / wygenerowane / unikalne / spełniające / próby schronisk**. Wszystkie surowe obserwacje, w tym rozgrzewki, zapisano w [benchmark_metrics_pilot.csv](benchmark_metrics_pilot.csv).

| Para | Kryterium | Algorytm | Mediana | Średnia | SD | Min | Maks | Liczniki | Dodatkowe Custom |
|---|---|---|---:|---:|---:|---:|---:|---|---|
| short | distance | greedy | 0.073 | 0.075 | 0.008 | 0.067 | 0.095 | 26 / 25 / 26 | - / - / - / - / - / - / - |
| short | distance | custom_off | 0.039 | 0.041 | 0.008 | 0.034 | 0.059 | 26 / 25 / 26 | 1 / 1 / 0 / 1 / 1 / 0 / 0 |
| short | distance | custom_intermediate | 21.807 | 21.228 | 2.171 | 17.262 | 23.905 | 56 / 54 / 56 | 6 / 2 / 4 / 2 / 1 / 0 / 0 |
| short | distance | dijkstra | 34.575 | 34.553 | 1.538 | 32.221 | 37.475 | 26 / 25 / 26 | - / - / - / - / - / - / - |
| short | distance | astar | 35.284 | 34.713 | 2.703 | 30.190 | 38.036 | 26 / 25 / 26 | - / - / - / - / - / - / - |
| short | time | greedy | 0.121 | 0.127 | 0.033 | 0.096 | 0.199 | 26 / 25 / 26 | - / - / - / - / - / - / - |
| short | time | custom_off | 0.075 | 0.099 | 0.052 | 0.063 | 0.235 | 26 / 25 / 26 | 1 / 1 / 0 / 1 / 1 / 0 / 0 |
| short | time | custom_intermediate | 19.428 | 19.670 | 2.360 | 16.041 | 22.985 | 82 / 79 / 82 | 7 / 3 / 4 / 3 / 1 / 0 / 0 |
| short | time | dijkstra | 34.457 | 34.949 | 2.625 | 31.868 | 40.307 | 26 / 25 / 26 | - / - / - / - / - / - / - |
| short | time | astar | 34.380 | 36.901 | 5.957 | 32.185 | 47.823 | 26 / 25 / 26 | - / - / - / - / - / - / - |
| medium | distance | greedy | 1.683 | 1.689 | 0.104 | 1.455 | 1.821 | 662 / 1257 / 670 | - / - / - / - / - / - / - |
| medium | distance | custom_off | 6.968 | 6.985 | 0.546 | 6.308 | 7.755 | 3476 / 6795 / 3484 | 1 / 1 / 0 / 1 / 1 / 0 / 0 |
| medium | distance | custom_intermediate | 87.033 | 87.631 | 1.294 | 85.932 | 90.078 | 9163 / 18003 / 9190 | 6 / 2 / 4 / 2 / 1 / 0 / 0 |
| medium | distance | dijkstra | 42.147 | 42.497 | 2.997 | 38.127 | 48.158 | 3476 / 6795 / 3484 | - / - / - / - / - / - / - |
| medium | distance | astar | 40.628 | 40.903 | 2.223 | 37.775 | 45.927 | 1840 / 3555 / 1850 | - / - / - / - / - / - / - |
| medium | time | greedy | 2.659 | 2.647 | 0.124 | 2.337 | 2.813 | 662 / 1257 / 670 | - / - / - / - / - / - / - |
| medium | time | custom_off | 23.716 | 23.864 | 1.659 | 21.905 | 27.670 | 4963 / 9791 / 4982 | 1 / 1 / 0 / 1 / 1 / 0 / 0 |
| medium | time | custom_intermediate | 271.486 | 288.700 | 33.163 | 269.353 | 376.887 | 24114 / 48552 / 24335 | 7 / 3 / 4 / 3 / 2 / 0 / 0 |
| medium | time | dijkstra | 57.567 | 58.070 | 1.773 | 55.269 | 61.058 | 4963 / 9791 / 4982 | - / - / - / - / - / - / - |
| medium | time | astar | 56.124 | 56.581 | 2.099 | 53.418 | 60.000 | 3684 / 7223 / 3699 | - / - / - / - / - / - / - |
| long | distance | greedy | 8.555 | 8.572 | 0.421 | 7.886 | 9.384 | 3040 / 6112 / 3063 | - / - / - / - / - / - / - |
| long | distance | custom_off | 55.636 | 56.033 | 1.409 | 54.341 | 58.115 | 22916 / 46395 / 23084 | 1 / 1 / 0 / 1 / 1 / 0 / 0 |
| long | distance | custom_intermediate | 1101.301 | 1111.996 | 25.782 | 1087.067 | 1170.341 | 176750 / 358609 / 178076 | 6 / 2 / 4 / 2 / 2 / 0 / 0 |
| long | distance | dijkstra | 83.814 | 84.117 | 2.816 | 80.856 | 91.099 | 22916 / 46395 / 23084 | - / - / - / - / - / - / - |
| long | distance | astar | 83.606 | 84.462 | 3.446 | 80.648 | 90.309 | 14648 / 29884 / 14836 | - / - / - / - / - / - / - |
| long | time | greedy | 12.687 | 12.723 | 0.462 | 11.728 | 13.404 | 3040 / 6112 / 3063 | - / - / - / - / - / - / - |
| long | time | custom_off | 121.609 | 122.348 | 3.183 | 118.177 | 127.430 | 22406 / 45366 / 22618 | 1 / 1 / 0 / 1 / 1 / 0 / 0 |
| long | time | custom_intermediate | 1307.659 | 1311.437 | 21.281 | 1288.098 | 1339.733 | 198521 / 402773 / 200089 | 7 / 3 / 4 / 3 / 2 / 0 / 0 |
| long | time | dijkstra | 149.633 | 150.201 | 4.849 | 144.596 | 161.396 | 22406 / 45366 / 22618 | - / - / - / - / - / - / - |
| long | time | astar | 143.317 | 145.097 | 3.964 | 140.712 | 153.105 | 17252 / 35219 / 17477 | - / - / - / - / - / - / - |

Zapisano **390 obserwacji**, w tym **90 rozgrzewek i 300 mierzonych przebiegów**. Przygotowanie współdzielonego kontekstu w zarejestrowanym przebiegu zajęło 3 522 656 800 ns i było poza wszystkimi pomiarami algorytmów. W każdym z 30 scenariuszy ścieżka, surowe parametry i koszt, liczniki oraz źródła wariantu były stałe we wszystkich 13 powtórzeniach. Kolumna `path_sha256` zawiera SHA-256 zwartego JSON z sekwencją ID węzłów. `raw_route_weight` przechowuje koszt zwrócony przez algorytm przed zaokrągleniem, `route_weight` jest polem prezentacyjnym, a `cost_check_fsum` podaje niezależną sumę wag. W każdym z 390 przebiegów przeszła kontrola legalności skierowanej ścieżki i zgodności obu niezaokrąglonych kosztów w tolerancji 10⁻¹⁰.

A* i Custom bez personalizacji wybrały w każdej z sześciu kombinacji pary i kryterium tę samą ścieżkę co Dijkstra i uzyskały zgodne koszty. Na długiej parze Greedy wybrał inną ścieżkę, droższą o 6,7968 km albo 130,0696 min zależnie od kryterium oceny. Custom Intermediate dla długiej pary i kryterium dystansu wybrał inną ścieżkę, o 0,094 km dłuższą niż u Dijkstry. Są to różnice między konfiguracjami. Wewnątrz każdej konfiguracji wyniki były powtarzalne.

## Zmodyfikowane pliki i gotowość

| Plik | Zakres |
|---|---|
| `backend/algorithms/common.py` | `SearchMetrics`, `calculate_route_totals`, `round_route_totals`, `build_algorithm_result` |
| `backend/algorithms/dijkstra.py`, `astar.py`, `greedy.py` | Punkty pomiarowe `calculate_route`, kolektor niepowodzeń i surowy wynik |
| `backend/algorithms/custom.py` | `calculate_route` i lokalne `search`, `totals_for`: zegary, liczenie prób, deduplikacja na potrzeby diagnostyki i koszt zewnętrznej bazy |
| `backend/routes/map_routes.py` | `route`, `combine_route_legs`, `build_single_route_response`: czasy przygotowania wariantu, agregacja i pola badawcze |
| `backend/tests/test_benchmark_metrics.py` | 17 przypadków sprawdzających kontrakt i metryki |
| `backend/reports/BENCHMARK_METRICS_VALIDATION.md` oraz `backend/reports/benchmark_metrics_pilot.csv` | Raport i surowe wyniki |

**Metryki są gotowe do wykorzystania przy przygotowaniu skryptów badawczych.** Pilotaż sprawdza poprawność pomiaru na aktualnej migawce. Czasy zależą od obciążenia i planowania wątków systemu, a obserwacje nie dają jeszcze podstaw do uogólnienia wydajności. Wariant B zweryfikowano funkcjonalnie bez włączania go do serii A. Rozsądne dalsze granice interpretacji to brak osobnej deduplikacji odwiedzonych węzłów, koszt bezpośrednio przypisany do zarejestrowanej ścieżki w grafie bez równoległych łuków, nieuwzględnianie transportu HTTP oraz odrębna rejestracja metryk niepowodzeń przez skrypt Python.
