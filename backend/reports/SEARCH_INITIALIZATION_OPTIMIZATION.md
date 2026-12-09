# Optymalizacja inicjalizacji wyszukiwania

## Stan początkowy

Gałąź `research/algorithm-benchmarks`, HEAD `379d8e6991249a2a335e15182409a3d44a5cd991`. Początkowy status zgłaszał 66 istniejących usunięć w `.codex-tmp/pdf-reader/`, sześć zmodyfikowanych plików backendu i pięć nieśledzonych plików z wcześniejszego etapu. Wersją odniesienia jest stan tych plików tuż przed zmianą, z obecną instrumentacją, więc nie utożsamiano jej z czystym HEAD.

[Weryfikacja czasu](BENCHMARK_TIMING_VERIFICATION.md) wykazała, że pełna inicjalizacja dominowała dla krótkich zapytań. [Raport A*](ASTAR_HEURISTIC_VALIDATION.md) dostarczył par i kryteriów kontroli zgodności. [Raport metryk](BENCHMARK_METRICS_VALIDATION.md) określił granice zegara i wariant A. Konfiguracje Custom pochodzą z [walidacji personalizacji](CUSTOM_PERSONALIZATION_VALIDATION.md).

## Zmiana i jej uzasadnienie

W `backend/algorithms/dijkstra.py:60–96` zmieniono `distances` i `previous`. W `backend/algorithms/astar.py:68–112` odpowiednikiem kosztu jest `g_score`.

```python
# Przed zmianą (Dijkstra)
distances = {node_id: float("inf") for node_id in graph}
previous = {node_id: None for node_id in graph}
distances[start] = 0
# Relaksacja: new_distance < distances[neighbor]
# Nieosiągalność: distances[end] == float("inf")
```

```python
# Po zmianie (Dijkstra)
infinity = float("inf")
distances = {start: 0}
previous = {start: None}
# Relaksacja: new_distance < distances.get(neighbor, infinity)
# Nieosiągalność: end not in distances
```

W obu wersjach koszt nieodkrytego węzła jest efektywnie nieskończony. Tylko ścisła poprawa zapisuje koszt i poprzednika oraz dodaje wpis do kopca. Każdy pobrany element ma już wpis kosztu, więc w kontroli nieaktualnych wpisów zachowano bezpośredni odczyt. Węzły z niepoprawionym kosztem nie mogły zostać użyte do rekonstrukcji. Węzeł startowy nadal ma poprzednika `None`. Format kopców, reguła rozstrzygania remisów, przerwanie po pobraniu celu oraz relaksacja i ponowne rozwijanie w A* pozostały takie same. Sprawdzenie obecności startu i celu w grafie działa nadal przed właściwą inicjalizacją.

Początkowa inicjalizacja miała koszt czasu i pamięci Θ(|V|) dla dwóch pełnych słowników. Teraz ma koszt Θ(1), a słowniki rosną do Θ(|V_odkryte|). W najgorszym przypadku wciąż mogą objąć cały graf. Pobranie przez `dict.get` zmienia koszt pojedynczej relaksacji, a część kosztu rozszerzania słowników występuje teraz podczas pracy pętli. Dlatego nie należy utożsamiać zmniejszenia inicjalizacji z identycznym zmniejszeniem pełnego czasu.

Punkty `selection_start`, `finish_selection` i pomiar statystyk pozostały w tych samych miejscach względem etapów. Tworzenie i rozszerzanie struktur stanowi część `route_selection_time_ns`, a `execution_time_ms` nadal obejmuje przygotowanie i statystyki. Pomiar przygotowania grafu oraz definicje liczników nie zmieniły się.

## Weryfikacja poprawności

Polecenie w obu przypadkach: `.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests`.

| Stan | Zaliczone testy | Zaliczone podtesty | Czas pytest |
|---|---:|---:|---:|
| Przed zmianą | 291 | 48 | 1,15 s |
| Po zmianie | 291 | 48 | 1,17 s |

Poprzednie implementacje skompilowano w pamięci z dokładnych lokalnych kopii źródeł pobranych przed edycją. SHA-256 kopii: Dijkstra `324facc98140e60e49e55cd93d10c015a412fb799540de8ca494afca3c45a324`, A* `969d1e364bbd5e1bf2730f589c6b486dfd0af48db4f8672144f58ac3afc2ee73`. Obie wersje korzystały z tych samych zależności i kontekstu.

Dodatkowa kontrola wykonała 112 bezpośrednich porównań dwóch wersji na skierowanym grafie, dla czterech kryteriów, siedmiu par i obu trybów przekazywania kontekstu. Graf zawierał łuki o zerowym koszcie dla dystansu i czasu, cykl o takim koszcie, równorzędne ścieżki i węzeł, którego koszt zostaje poprawiony przed pobraniem starego wpisu z kopca. Próby objęły także nieistniejący start i cel, nieosiągalność oraz start równy celowi. Osobne 113. porównanie wymusiło ponowne rozwinięcie w A* za pomocą kontrolowanej heurystyki tylko w procesie testowym. W obu wersjach odnotowano pięć pobrań.

Dla grafu z mapy powtórzono wszystkie 12 par i cztery kryteria z raportu A*. To 48 porównań A* z Dijkstrą i 96 porównań przed/po. W każdym porównaniu przed/po zgadzały się sekwencje węzłów, surowe i prezentacyjne parametry, waga, pozostałe pola wyniku i liczniki. Powtórzenie niezależnie przeliczyło koszt przez `math.fsum` po skierowanych łukach. Koszty obu algorytmów były zgodne z własnymi ścieżkami i ze sobą w tolerancji bezwzględnej 10⁻¹⁰.

## Sparowany pilotaż na rzeczywistym grafie

Użyto tego samego współdzielonego `RoutingContext`, bez przekazywania bazy do Custom. Pary to `node/8709973240 → node/460928132` (short), `node/460928364 → node/3653329333` (medium) i `node/1103336431 → node/11134971931` (long). Wykonano po trzy rozgrzewki i dziesięć mierzonych rund dla obu kryteriów. Kolejność Dijkstra, A*, Greedy, Custom bez profilu i Custom Intermediate przesuwano cyklicznie o 2, 3 i 4 pozycje w rozgrzewkach oraz o 0–4 dwukrotnie w pomiarach. Na każdej pozycji uruchamiano przed/po w naprzemiennej kolejności, w tym samym procesie. Kontrole Greedy i Custom używały tej samej funkcji w obu seriach.

Każdy CSV zawiera 390 obserwacji, w tym 90 rozgrzewek. Kolumna `route_weight` przechowuje koszt surowy, a `path_sha256` to SHA-256 listy identyfikatorów połączonych przecinkiem. W obrębie 30 scenariuszy zgodność ścieżek, surowych parametrów i liczników przed/po oraz między powtórzeniami sprawdzono automatycznie. [Surowe wyniki przed](search_initialization_pilot_before.csv) · [surowe wyniki po](search_initialization_pilot_after.csv).

W tabeli podano mediany w ms z dziesięciu rund. Redukcja jest liczona jako 100·(przed−po)/przed. Dodatni wynik oznacza krótszy czas. Szeroki czas to dotychczasowe `execution_time_ms`. Fluktuacje na wierszach kontrolnych ilustrują zmienność diagnostyczną.

| Para | Kryterium | Algorytm | Wybór przed [ms] | Wybór po [ms] | Redukcja wyboru | Szeroki przed [ms] | Szeroki po [ms] |
|---|---|---|---:|---:|---:|---:|---:|
| short | distance | dijkstra | 59.5573 | 0.0822 | +99.86% | 60.1465 | 0.6215 |
| short | distance | astar | 59.6696 | 0.1703 | +99.71% | 60.1770 | 0.7780 |
| short | distance | greedy | 0.1270 | 0.1303 | -2.68% | 0.6475 | 0.6295 |
| short | distance | custom_off | 0.0690 | 0.0710 | -2.90% | 0.5700 | 0.5815 |
| short | distance | custom_intermediate | 38.3292 | 37.1356 | +3.11% | 38.3640 | 37.1820 |
| short | time | dijkstra | 60.6981 | 0.1598 | +99.74% | 61.2480 | 0.7070 |
| short | time | astar | 58.4969 | 0.2226 | +99.62% | 59.0400 | 0.7230 |
| short | time | greedy | 0.2139 | 0.2134 | +0.23% | 0.7415 | 0.7350 |
| short | time | custom_off | 0.1406 | 0.1409 | -0.25% | 0.6530 | 0.6120 |
| short | time | custom_intermediate | 38.3899 | 37.7458 | +1.68% | 38.4225 | 37.7870 |
| medium | distance | dijkstra | 71.7944 | 10.6448 | +85.17% | 81.2340 | 20.2865 |
| medium | distance | astar | 70.3611 | 10.7225 | +84.76% | 79.4945 | 19.4625 |
| medium | distance | greedy | 3.2475 | 3.4802 | -7.17% | 11.8175 | 12.4045 |
| medium | distance | custom_off | 12.7579 | 13.0383 | -2.20% | 22.0340 | 23.2775 |
| medium | distance | custom_intermediate | 173.7181 | 178.0845 | -2.51% | 173.7950 | 178.1670 |
| medium | time | dijkstra | 102.1165 | 40.2306 | +60.60% | 111.9425 | 49.7065 |
| medium | time | astar | 98.9513 | 38.8700 | +60.72% | 108.2495 | 47.8910 |
| medium | time | greedy | 5.5117 | 5.8999 | -7.04% | 14.6685 | 14.6165 |
| medium | time | custom_off | 43.9036 | 44.1148 | -0.48% | 53.1810 | 53.4560 |
| medium | time | custom_intermediate | 518.9769 | 531.8234 | -2.48% | 519.1735 | 531.9515 |
| long | distance | dijkstra | 119.8194 | 67.6832 | +43.51% | 139.9090 | 89.4250 |
| long | distance | astar | 119.1582 | 75.9214 | +36.29% | 134.8105 | 94.1205 |
| long | distance | greedy | 12.4381 | 12.2567 | +1.46% | 40.2030 | 41.8385 |
| long | distance | custom_off | 84.9741 | 85.0147 | -0.05% | 101.0190 | 101.4615 |
| long | distance | custom_intermediate | 1607.2653 | 1618.6387 | -0.71% | 1607.6230 | 1618.8115 |
| long | time | dijkstra | 148.1763 | 112.5020 | +24.08% | 158.7605 | 123.3430 |
| long | time | astar | 139.9284 | 106.7993 | +23.68% | 150.8735 | 117.7300 |
| long | time | greedy | 12.3405 | 12.2071 | +1.08% | 29.1910 | 29.1690 |
| long | time | custom_off | 121.8909 | 122.0837 | -0.16% | 132.9390 | 133.0340 |
| long | time | custom_intermediate | 1287.4265 | 1293.1615 | -0.45% | 1287.5730 | 1293.2980 |

Dla Dijkstry i A* mediana poprawiła się we wszystkich 12 scenariuszach algorytm–para–kryterium, o **23,68–99,86%**. Bazowe mediany krótkiej trasy w bieżącym procesie różnią się od tych w historycznym pilotażu. Raportowane procenty pochodzą ze sparowanych serii, dlatego nie mieszają tych przebiegów. Czasy pozostają diagnostyczne.

## Skalowanie grafu i koszt pętli

Przypadek mały był łańcuchem czterech węzłów. W pozostałych zachowano ten sam łańcuch 26 węzłów, dodając rozłączne dwuwęzłowe składowe ze skierowanym łukiem. Każdy łuk miał koszt dystansu 0,1 km, a współrzędne były identyczne. Dla każdej wersji i rozmiaru zbudowano stan zapytania nad jednym wcześniej przygotowanym kontekstem danego rozmiaru. Po trzech rozgrzewkach wykonano dziesięć sparowanych pomiarów. Znaczniki inicjalizacji i pętli dodano w kopiach w pamięci, przed inicjalizacją i po wyjściu z pętli. W każdym pomiarze licznik pozostał równy 26 pobraniom, 25 łukom i 26 dodaniom do kolejki, z wyjątkiem przypadku czterowęzłowego (4 / 3 / 4). [Surowe skalowanie przed](search_initialization_scaling_before.csv) · [surowe skalowanie po](search_initialization_scaling_after.csv).

| Węzły | Algorytm | Inicjacja przed [ms] | Inicjacja po [ms] | Pętla przed [ms] | Pętla po [ms] | Wybór przed [ms] | Wybór po [ms] |
|---:|---|---:|---:|---:|---:|---:|---:|
| 4 | dijkstra | 0.0011 | 0.0004 | 0.0030 | 0.0032 | 0.0050 | 0.0044 |
| 4 | astar | 0.0023 | 0.0015 | 0.0048 | 0.0048 | 0.0080 | 0.0072 |
| 26 | dijkstra | 0.0039 | 0.0005 | 0.0161 | 0.0174 | 0.0217 | 0.0196 |
| 26 | astar | 0.0052 | 0.0017 | 0.0324 | 0.0337 | 0.0394 | 0.0371 |
| 1026 | dijkstra | 0.1237 | 0.0005 | 0.0160 | 0.0174 | 0.1418 | 0.0198 |
| 1026 | astar | 0.1257 | 0.0017 | 0.0330 | 0.0342 | 0.1617 | 0.0377 |
| 10026 | dijkstra | 1.3934 | 0.0006 | 0.0197 | 0.0202 | 1.4162 | 0.0231 |
| 10026 | astar | 1.4062 | 0.0021 | 0.0381 | 0.0377 | 1.4471 | 0.0420 |
| 100026 | dijkstra | 21.5184 | 0.0021 | 0.0457 | 0.0292 | 21.5707 | 0.0355 |
| 100026 | astar | 22.1867 | 0.0046 | 0.0595 | 0.0394 | 22.2513 | 0.0473 |
| 120636 | dijkstra | 23.4959 | 0.0021 | 0.0406 | 0.0288 | 23.5441 | 0.0357 |
| 120636 | astar | 24.4919 | 0.0046 | 0.0572 | 0.0391 | 24.5527 | 0.0467 |

Przy 120 636 węzłach koszt inicjacji spadł z ok. 23–24 ms do ok. 2–5 µs. Drobne wahania czasu przy dużej mapie pozostają możliwe przez pamięć podręczną i planowanie wątków. Kod wykonuje stałą liczbę operacji przed pętlą. Dla 26 węzłów pętla Dijkstry wydłużyła się z 0,0161 do 0,0174 ms, a pętla A* z 0,0324 do 0,0337 ms. Na większych grafach syntetycznych kierunek różnicy nie był jednolity. Ten eksperyment mierzy pętlę w kontrolowanym grafie, a nie izolowany koszt pętli na rzeczywistych trasach. Pełne czasy wyboru w rzeczywistych scenariuszach spadły, również dla długich tras.

## Zmienione pliki i gotowość

- `backend/algorithms/dijkstra.py` i `backend/algorithms/astar.py` — inicjalizacja i odczyty kosztu w `calculate_route`.
- Ten raport oraz cztery CSV z nowymi pomiarami.

Pierwotne pliki CSV nadal mają SHA-256 `9cc116f827b7cefe207bde6e0ace466b5de2c09994db40058c0d7d4905cbd1f2` dla pilotażu i `b3858af4d2444b487812ea4bcc5fe4710bc7683398e071dcd2573c78a239deb3` dla profilowania. Greedy, Custom, funkcje kosztu, heurystyka, graf i kontrakty API pozostają takie same.

**Implementacje są gotowe do końcowych badań wydajności.** Optymalizacja zmieniła reprezentację stanu zapytania i zachowała porównywalną definicję metryk. Wyniki starej i nowej wersji należy identyfikować w danych badawczych według wersji kodu. Czasy z tego raportu służą ocenie zmiany i nie zastępują właściwego badania.
