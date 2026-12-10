# Narzędzia badawcze HikeUp

`01_route_comparison/` zawiera konfigurację porównania z Mapy.com. `scripts/` zawiera polecenia, a `tests/` automatyczną walidację na danych syntetycznych. Badania II i III zapisują osobne przebiegi odpowiednio w `02_personalization/results/` i `03_performance/results/`.

Skrypty służą do wyszukania POI, wyznaczania tras, odczytu plików GPX, porównania geometrii oraz generowania tabel, wykresów i map. Wspólna konfiguracja i formaty danych są w `scripts/study.py`.

Instalację zależności, konfigurację scenariuszy, import GPX, uruchomienie analizy i testy opisuje [instrukcja badania I](01_route_comparison/README.md). Zachowaj istniejące przebiegi i ich manifesty w archiwum badań. Wyniki walidacji narzędzi zawiera [raport](RESEARCH_TOOLS_VALIDATION.md).


## Badanie II. Personalizacja

Uruchom z katalogu głównego repozytorium. Przykład przechodzi przez pełną macierz dla jednego scenariusza demonstracyjnego.

```powershell
$py = ".venv_new/Scripts/python.exe"
& $py -B research/scripts/run_experiments.py personalization --scenario demo-zmarzle --profile beginner --limit max_distance_km=8 --limit max_time_min=240
```

Dla każdego scenariusza i kryterium (`distance`, `time`) runner porównuje Custom off z trzema gotowymi profilami i wariantem indywidualnym. `--profile` określa profil bazowy wariantu indywidualnego. Opcję `--limit` można powtarzać dla sześciu pól akceptowanych przez aplikację. Dla każdej konfiguracji porównujemy schroniska wyłączone i włączone oraz `q=2,4,6`.

`personalization.csv` zawiera po dwa wiersze off/on na parę porównawczą. Obie ścieżki są oceniane względem tych samych progów, z objazdem odniesionym do najkrótszej trasy dystansowej. Kolumna `constraint_checks` zapisuje progi, wartości, jednostki i wielkości przekroczeń. Braki SAC mają osobny status. Porównanie korzysta z parametrów tras, naruszeń i rzeczywiście odwiedzonych węzłów schronisk. Kolumny `vs_off` i `vs_no_shelter` pokazują zmianę ścieżki oraz podpisaną różnicę dystansu i czasu dla dwóch różnych odniesień. Wiersze off są powtarzane dla kolejnych par, lecz wskazują współdzielony artefakt JSON/GPX. Przy agregacji jednostką porównania jest para, a nie liczba powtórzonych wierszy off.

## Badanie III. Wydajność

```powershell
& $py -B research/scripts/run_experiments.py performance --scenario demo-zmarzle --profile intermediate
```

Runner przygotowuje jeden `RoutingContext`, po czym dla każdego scenariusza i kryterium wykonuje trzy rozgrzewki i dwadzieścia pomiarów pięciu metod. Custom w obu wariantach sam oblicza bazę. W rundach pomiarowych każda metoda występuje dokładnie cztery razy na każdej pozycji. Manifest zapisuje kolejność i osobny czas przygotowania kontekstu.

`timings.csv` zawiera czasy `route_selection_time_ns`, status, liczniki, identyfikator ścieżki w postaci SHA-256 i surowy koszt. `visited_nodes` liczy pobrania przetwarzane przez algorytm, a `queue_pushes` zarejestrowane dodania do kolejki. Instrumentacja nie liczy wszystkich zdjęć z kolejki, w szczególności pominiętych nieaktualnych wpisów. Różnica kosztu jest liczona względem Dijkstry z tej samej rundy. Przy zerowym koszcie bazowym dostępna jest różnica bezwzględna. `summary.csv` agreguje wyłącznie powtórzenia mierzone, osobno według scenariusza, kryterium, metody i statusu. Podaje medianę, średnią, minimum, maksimum, kwartyle metodą inkluzywną i IQR w nanosekundach.

## Wybór scenariuszy

Oba polecenia domyślnie czytają `research/01_route_comparison/scenarios.csv`. Użyj `--study-dir` do wskazania innego katalogu z tabelą o tym samym formacie. Badania II i III korzystają z kategorii zapisanej w tabeli i nie wymagają GPX referencyjnego. Pominięcie `--scenario` uruchamia wszystkie aktywne wiersze. `--output-dir` pozwala wskazać inny katalog nadrzędny. Każdy przebieg dostaje własny katalog, manifest i zarchiwizowaną konfigurację scenariuszy.
