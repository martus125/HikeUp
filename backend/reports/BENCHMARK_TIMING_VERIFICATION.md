# Weryfikacja czasu algorytmów trasowania

Stan na 9 grudnia 2026 r. Gałąź badawcza, HEAD `379d8e6`, z lokalnymi zmianami implementującymi metryki opisane w [raporcie pilotażu](BENCHMARK_METRICS_VALIDATION.md). Weryfikacja zachowała te zmiany. Python 3.12.9 z `.venv_new/Scripts/python.exe`.

## Przyczyna różnicy

Dijkstra i A* tworzą przy **każdym zapytaniu dwa słowniki zawierające wszystkie węzły**. Na aktualnym grafie to po 120 636 wpisów w każdym słowniku. Custom bez personalizacji i Greedy zaczynają od struktur zawierających tylko start i dołączają kolejne węzły w trakcie wyszukiwania. Liczniki kolejki i analizowanych łuków nie obejmują pracy wykonanej przez dwa przebiegi inicjalizujące słowniki. To wyjaśnia, dlaczego identyczne 26 pobrań, 25 analiz i 26 operacji dodania do kolejki daje czasy różniące się o prawie trzy rzędy wielkości.

Z [pierwotnego CSV](benchmark_metrics_pilot.csv) ponownie wyliczono mediany z dziesięciu obserwacji `measured` dla `short` / `distance`. Wszystkie cztery warianty miały to samo SHA-256 ścieżki i dokładnie tę samą zapisaną wartość surowego kosztu 0,24919999999999998 km. Custom miał `baseline_reused=False`. W całym CSV było 300 pomiarów i 90 rozgrzewek, wszystkie w wariancie A.

| Algorytm | Wybór ścieżki [ms] | Pobranie struktur grafu [ms] | Statystyki wyniku [ms] |
|---|---:|---:|---:|
| Dijkstra | 34,57475 | 0,00120 | 0,27260 |
| A* | 35,28430 | 0,00215 | 0,27750 |
| Greedy | 0,07265 | 0,00220 | 0,24275 |
| Custom bez profilu | 0,03860 | 0,00190 | 0,23900 |

Nowe profilowanie tej samej pary przypisało **30,7831 ms** do samej inicjalizacji Dijkstry i **30,9993 ms** do inicjalizacji A*. Ich pętle kolejki miały odpowiednio **0,0415 ms** i **0,0619 ms**. Niezależny eksperyment ze stałymi 26 pobraniami i rosnącą liczbą nieosiągalnych węzłów odtworzył ten efekt. Koszt inicjalizacji wzrósł do ok. 25 ms przy 120 636 węzłach syntetycznych, podczas gdy mediana pętli pozostała poniżej 0,07 ms.

## Co rzeczywiście robi kod

| Implementacja i lokalizacja | Stan początkowy | Praca w pętli |
|---|---|---|
| `backend/algorithms/dijkstra.py:60–97`, `calculate_route` | `distances = {node_id: float("inf") for node_id in graph}` oraz `previous = {node_id: None for node_id in graph}`. Potem `distances[start] = 0` i kopiec `[(0,start)]`. | Relaksacja przez bezpośredni dostęp do `distances[neighbor]`. Odrzuca nieaktualne wpisy po porównaniu kosztu. Brak osobnego zbioru odwiedzonych. |
| `backend/algorithms/astar.py:68–111`, `calculate_route` | Te same dwie pełne inicjalizacje z `g_score` zamiast `distances`. Pierwszy kopiec zawiera `(h(start),0,start)`. | Poprawa g aktualizuje poprzednika, a priorytet to g+h. Kontrola nieaktualnych wpisów pozwala na ponowne rozwinięcie po poprawie g. Brak osobnego zbioru odwiedzonych. |
| `backend/algorithms/greedy.py:69–119`, `calculate_route` | `visited = set()`, `previous = {start: None}`, `cost_so_far = {start: 0}`, kopiec `[(h(start),start)]`. | Pierwsze odkrycie węzła zapisuje poprzednika i koszt. Priorytet zależy od heurystyki. Zbiór odwiedzonych rośnie przy prawidłowych pobraniach. |
| `backend/algorithms/custom.py:29–52,296–319,336–357`, `_search_graph` i `calculate_route` | `scores, previous = {start: 0.0}, {start: None}`, kopiec `[(0.0,start)]`. | Domyślną wartością brakującego kosztu jest nieskończoność przez `scores.get(...)`. Zapis następuje przy poprawie, wpisy nieaktualne są pomijane. Bez personalizacji i bez przekazanej bazy wykonywane jest jedno wyszukiwanie jednokosztowe. |

Dijkstra i A* iterują po całym `graph` dwukrotnie. Jest to budowa stanu pojedynczego zapytania. Węzły o koszcie nieskończonym nie trafiają z tego powodu do kolejki. `float("inf")` jest dodatkowo wywoływane w każdej iteracji pierwszego słownika. Custom i Greedy też ponoszą koszt alokacji, haszowania i rozszerzania słowników podczas pracy, ale liczba wpisów zależy u nich od odkrytych węzłów. Lokalna wydajność pętli może różnić się przy równych licznikach. Na długiej trasie gęsto wypełniany Custom miał większy czas pętli niż Dijkstra, choć jego łączny czas wyboru nadal był mniejszy. Kod Custom używa dodatkowego wywołania funkcji wagi i `dict.get`, których koszt nie wynika z liczników kolejki.

## Granice zegara i współdzielenie grafu

- Dijkstra zaczyna `selection_start` w linii 53, A* w 61, Greedy w 62. W każdym przypadku stan zapytania powstaje po tej linii. Zegar kończy się przez `metrics.finish_selection` bezpośrednio po `reconstruct_path` odpowiednio w liniach 106, 122 i 127. Dopiero potem mierzone jest `calculate_route_totals`.
- Custom zaczyna `selection_start` w linii 280. W trybie ogólnym wewnętrzne `search` obejmuje przygotowanie wagi, wywołanie `_search_graph` i rekonstrukcję. `finish_selection()` w linii 348 zatrzymuje zegar przed `totals_for` w linii 354. Mały narzut wyboru, w tym ustawienie domyślnych limitów i rozpoznanie braku bazy, jest uwzględniony w głównym czasie. `SearchMetrics.finish_selection` w `backend/algorithms/common.py:45–49` korzysta ze wspólnego mechanizmu `perf_counter_ns`.
- [Raport pilotażu](BENCHMARK_METRICS_VALIDATION.md) opisuje osobne uruchomienia z jednym kontekstem. CSV potwierdza wariant A i brak użycia bazy Custom, ale nie przechowuje identyfikatora obiektu kontekstu. W nowej próbie wszystkie cztery funkcje dostały ten sam obiekt z pojedynczego `load_routing_context()`. W kopiach profilowanych dodatkowo podmieniono dostępne funkcje budowy grafu, indeksów i kalibracji na asercje. Żadna nie została wywołana. `backend/services/routing_context.py:34–74` buduje indeksy i buforuje kontekst; ścieżki korzystające z kontekstu pobierają istniejące referencje.
- W mierzonej fazie nie ma kopiowania grafu, wczytywania pliku ani kalibracji A*. Dwa pełne przebiegi Dijkstry i A* są jedynym stwierdzonym przejściem po całej kolekcji węzłów w fazie wyboru tej próby. Statystyki przechodzą po wynikowej ścieżce i analizują pobliskie schroniska po zatrzymaniu zegara głównego.
- Główna miara kończy się na wyborze ścieżki i nie jest czasem całego wywołania. Stan Dijkstry i A* istnieje jeszcze podczas obliczania statystyk, natomiast część pomocniczego stanu Custom zwalnia się już po powrocie z funkcji wewnętrznej. Tę różnicę cyklu życia należy uwzględnić, jeśli przyszłe badanie ma mierzyć całkowitą latencję lub alokacje. Profilowanie wykazało osobno, że źródłem obserwowanej różnicy jest koszt inicjalizacji.

## Profilowanie

Na trzech parach z pilotażu uruchomiono oba kryteria. Krótka para to `node/8709973240 → node/460928132`, średnia `node/460928364 → node/3653329333`, długa `node/1103336431 → node/11134971931`. Kolejność Dijkstra, A*, Greedy, Custom przesuwano cyklicznie. Na scenariusz były dwie rundy rozgrzewające i osiem mierzonych, z dwiema obserwacjami dla każdej pozycji algorytmu. W każdej obserwacji wykonano wersję oryginalną i profilowaną, naprzemiennie zmieniając ich kolejność. Porównano ścieżki, surowe statystyki, koszty i liczniki. Były zgodne w każdej parze wywołań.

Znaczniki `perf_counter_ns` dodano tylko w kopii funkcji wykonywanej w pamięci. **Inicj.** obejmuje utworzenie stanu wyszukiwania do wejścia do `while queue`. **Pętla** to czas od wejścia do pętli do jej opuszczenia. **Rek.** to wywołanie `reconstruct_path`. **Stat.** to wywołanie `calculate_route_totals`, bez zaokrąglania prezentacji. **Gł. prof.** i **Gł. orig.** to główny czas z profilowanej i oryginalnej wersji. **Reszta** oznacza część głównego czasu poza trzema zmierzonymi etapami, w tym przygotowanie funkcji wyszukiwania Custom i narzut znaczników. **Przyg.** to czas pozyskania struktur z kontekstu w oryginalnej wersji. Wszystkie czasy w tabelach to mediany w ms, a poszczególne mediany nie muszą sumować się do mediany łącznej. `Custom` zawsze oznacza tryb bez personalizacji i bez dostarczonej bazy. Liczniki to pobrania / łuki / dodania. [Nowe surowe pomiary (384 wiersze CSV)](benchmark_timing_profile.csv).

| Para | Kryterium | Algorytm | Inicj. | Pętla | Rek. | Stat. | Gł. prof. | Gł. orig. | Reszta | Przyg. | Liczniki |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| short | distance | dijkstra | 30.7831 | 0.0415 | 0.0041 | 0.2640 | 30.8380 | 31.1578 | 0.0069 | 0.0024 | 26 / 25 / 26 |
| short | distance | astar | 30.9993 | 0.0619 | 0.0035 | 0.2716 | 31.0821 | 30.2878 | 0.0063 | 0.0037 | 26 / 25 / 26 |
| short | distance | greedy | 0.0060 | 0.0518 | 0.0022 | 0.2362 | 0.0628 | 0.0623 | 0.0027 | 0.0018 | 26 / 25 / 26 |
| short | distance | custom | 0.0006 | 0.0261 | 0.0015 | 0.2269 | 0.0378 | 0.0344 | 0.0094 | 0.0015 | 26 / 25 / 26 |
| short | time | dijkstra | 33.2952 | 0.0796 | 0.0044 | 0.2809 | 33.3871 | 31.5605 | 0.0071 | 0.0029 | 26 / 25 / 26 |
| short | time | astar | 32.6921 | 0.0947 | 0.0032 | 0.2476 | 32.8077 | 32.5528 | 0.0063 | 0.0034 | 26 / 25 / 26 |
| short | time | greedy | 0.0060 | 0.0858 | 0.0021 | 0.2317 | 0.0973 | 0.0961 | 0.0026 | 0.0019 | 26 / 25 / 26 |
| short | time | custom | 0.0007 | 0.0618 | 0.0018 | 0.2251 | 0.0727 | 0.0674 | 0.0095 | 0.0014 | 26 / 25 / 26 |
| medium | distance | dijkstra | 32.0765 | 6.1745 | 0.0644 | 4.5084 | 38.2458 | 39.3068 | 0.0080 | 0.0018 | 3476 / 6795 / 3484 |
| medium | distance | astar | 32.6358 | 4.6832 | 0.0608 | 4.6563 | 37.7266 | 38.1833 | 0.0063 | 0.0027 | 1840 / 3555 / 1850 |
| medium | distance | greedy | 0.0074 | 1.4762 | 0.0282 | 4.5851 | 1.5191 | 1.5762 | 0.0034 | 0.0016 | 662 / 1257 / 670 |
| medium | distance | custom | 0.0006 | 6.3888 | 0.0280 | 4.1494 | 6.4654 | 6.3899 | 0.0510 | 0.0022 | 3476 / 6795 / 3484 |
| medium | time | dijkstra | 34.7897 | 21.7077 | 0.0877 | 4.4113 | 56.2450 | 55.1161 | 0.0081 | 0.0021 | 4963 / 9791 / 4982 |
| medium | time | astar | 34.4527 | 20.1215 | 0.0913 | 4.4523 | 54.7088 | 55.1410 | 0.0073 | 0.0029 | 3684 / 7223 / 3699 |
| medium | time | greedy | 0.0085 | 2.6372 | 0.0348 | 4.9094 | 2.6864 | 2.7727 | 0.0043 | 0.0021 | 662 / 1257 / 670 |
| medium | time | custom | 0.0009 | 24.0196 | 0.0575 | 4.9184 | 24.1671 | 24.6166 | 0.0995 | 0.0026 | 4963 / 9791 / 4982 |
| long | distance | dijkstra | 33.2749 | 46.3625 | 0.2157 | 11.0745 | 79.6235 | 80.9689 | 0.0083 | 0.0022 | 22916 / 46395 / 23084 |
| long | distance | astar | 33.9121 | 44.5913 | 0.2274 | 11.0638 | 78.7968 | 78.1881 | 0.0068 | 0.0034 | 14648 / 29884 / 14836 |
| long | distance | greedy | 0.0069 | 7.2745 | 0.0938 | 15.8113 | 7.3728 | 7.6532 | 0.0046 | 0.0021 | 3040 / 6112 / 3063 |
| long | distance | custom | 0.0009 | 53.0247 | 0.1479 | 11.2664 | 53.9605 | 54.5781 | 0.7692 | 0.0024 | 22916 / 46395 / 23084 |
| long | time | dijkstra | 33.9627 | 110.4552 | 0.2220 | 10.8496 | 144.4988 | 144.9984 | 0.0081 | 0.0023 | 22406 / 45366 / 22618 |
| long | time | astar | 33.0266 | 104.3872 | 0.2260 | 11.1235 | 138.5549 | 138.5845 | 0.0069 | 0.0027 | 17252 / 35219 / 17477 |
| long | time | greedy | 0.0072 | 11.8857 | 0.1240 | 16.3569 | 12.0284 | 12.2907 | 0.0047 | 0.0019 | 3040 / 6112 / 3063 |
| long | time | custom | 0.0010 | 118.0211 | 0.1537 | 10.7636 | 119.0874 | 118.1514 | 0.7954 | 0.0025 | 22406 / 45366 / 22618 |

### Kontrolowany wzrost grafu

Mały graf zawiera cztery węzły połączone w skierowany łańcuch. Dla pozostałych rozmiarów zachowano ten sam łańcuch 26 węzłów i 25 łuków o długości 0,1 km, a dodatkowe węzły tworzono parami połączonymi skierowanym łukiem w rozłącznych składowych. Dzięki temu węzły rzeczywiście znajdowały się w `context.graph`, lecz nie mogły zostać odkryte. Współrzędne były identyczne, aby w tym eksperymencie wykluczyć wpływ geometrii priorytetu. Kontekst budowano przed pomiarami danego rozmiaru. Test potwierdził liczniki 26 / 25 / 26 w każdym większym grafie i 4 / 3 / 4 na grafie małym. Skalowanie zależy od rozmiaru oraz właściwości pamięci i kluczy; dokładny czas dla grafu syntetycznego nie musi być identyczny z czasem dla mapy.

| Węzły | Kryterium | Algorytm | Inicj. | Pętla | Rek. | Stat. | Gł. prof. | Gł. orig. | Reszta | Przyg. | Liczniki |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 4 | distance | dijkstra | 0.0011 | 0.0031 | 0.0007 | 0.0132 | 0.0060 | 0.0052 | 0.0009 | 0.0005 | 4 / 3 / 4 |
| 4 | distance | astar | 0.0024 | 0.0050 | 0.0006 | 0.0135 | 0.0089 | 0.0081 | 0.0009 | 0.0006 | 4 / 3 / 4 |
| 4 | distance | greedy | 0.0017 | 0.0056 | 0.0006 | 0.0131 | 0.0088 | 0.0086 | 0.0009 | 0.0005 | 4 / 3 / 4 |
| 4 | distance | custom | 0.0003 | 0.0043 | 0.0006 | 0.0143 | 0.0094 | 0.0083 | 0.0041 | 0.0009 | 4 / 3 / 4 |
| 26 | distance | dijkstra | 0.0040 | 0.0164 | 0.0014 | 0.0756 | 0.0227 | 0.0212 | 0.0009 | 0.0006 | 26 / 25 / 26 |
| 26 | distance | astar | 0.0053 | 0.0325 | 0.0015 | 0.0759 | 0.0401 | 0.0391 | 0.0009 | 0.0006 | 26 / 25 / 26 |
| 26 | distance | greedy | 0.0018 | 0.0362 | 0.0015 | 0.0754 | 0.0404 | 0.0402 | 0.0009 | 0.0005 | 26 / 25 / 26 |
| 26 | distance | custom | 0.0003 | 0.0232 | 0.0014 | 0.0759 | 0.0292 | 0.0280 | 0.0043 | 0.0009 | 26 / 25 / 26 |
| 1026 | distance | dijkstra | 0.1310 | 0.0163 | 0.0016 | 0.0772 | 0.1507 | 0.1525 | 0.0011 | 0.0006 | 26 / 25 / 26 |
| 1026 | distance | astar | 0.1300 | 0.0326 | 0.0016 | 0.0780 | 0.1651 | 0.1664 | 0.0010 | 0.0006 | 26 / 25 / 26 |
| 1026 | distance | greedy | 0.0021 | 0.0368 | 0.0016 | 0.0759 | 0.0412 | 0.0403 | 0.0009 | 0.0005 | 26 / 25 / 26 |
| 1026 | distance | custom | 0.0004 | 0.0240 | 0.0014 | 0.0777 | 0.0308 | 0.0289 | 0.0050 | 0.0010 | 26 / 25 / 26 |
| 10026 | distance | dijkstra | 1.2478 | 0.0175 | 0.0018 | 0.0795 | 1.2688 | 1.3571 | 0.0015 | 0.0008 | 26 / 25 / 26 |
| 10026 | distance | astar | 1.2873 | 0.0347 | 0.0019 | 0.0784 | 1.3251 | 1.3271 | 0.0019 | 0.0008 | 26 / 25 / 26 |
| 10026 | distance | greedy | 0.0024 | 0.0381 | 0.0018 | 0.0783 | 0.0440 | 0.0425 | 0.0011 | 0.0007 | 26 / 25 / 26 |
| 10026 | distance | custom | 0.0004 | 0.0234 | 0.0015 | 0.0774 | 0.0316 | 0.0302 | 0.0056 | 0.0012 | 26 / 25 / 26 |
| 100026 | distance | dijkstra | 20.8193 | 0.0438 | 0.0043 | 0.1069 | 20.8719 | 21.1065 | 0.0068 | 0.0018 | 26 / 25 / 26 |
| 100026 | distance | astar | 21.0025 | 0.0620 | 0.0034 | 0.1077 | 21.0843 | 20.9718 | 0.0060 | 0.0026 | 26 / 25 / 26 |
| 100026 | distance | greedy | 0.0056 | 0.0478 | 0.0022 | 0.0866 | 0.0582 | 0.0669 | 0.0024 | 0.0016 | 26 / 25 / 26 |
| 100026 | distance | custom | 0.0007 | 0.0256 | 0.0018 | 0.0824 | 0.0381 | 0.0350 | 0.0093 | 0.0016 | 26 / 25 / 26 |
| 120636 | distance | dijkstra | 24.5851 | 0.0439 | 0.0043 | 0.1066 | 24.6453 | 24.8407 | 0.0072 | 0.0019 | 26 / 25 / 26 |
| 120636 | distance | astar | 24.6495 | 0.0607 | 0.0035 | 0.1051 | 24.7203 | 24.5646 | 0.0062 | 0.0029 | 26 / 25 / 26 |
| 120636 | distance | greedy | 0.0054 | 0.0465 | 0.0022 | 0.0819 | 0.0572 | 0.0542 | 0.0026 | 0.0014 | 26 / 25 / 26 |
| 120636 | distance | custom | 0.0006 | 0.0252 | 0.0017 | 0.0808 | 0.0360 | 0.0338 | 0.0090 | 0.0014 | 26 / 25 / 26 |

## Ocena i rekomendacja

Porównanie jest metodologicznie poprawne jako pomiar **aktualnych implementacji przy jednym przygotowanym grafie**. W głównej mierze należy zostawić inicjalizację, bo aplikacja wykonuje ją przy każdym zapytaniu. W pracy warto podać równocześnie czas pełnego wyboru, fazę inicjalizacji i liczniki pracy kolejki. Takie zestawienie ogranicza ryzyko wnioskowania o całej metodzie na podstawie pojedynczej implementacji. Wynik Custom bez profilu opisuje jego tryb jednokosztowy; o koszcie personalizacji mówią oddzielne przebiegi profilowe. Wyniki Greedy trzeba interpretować razem z kosztem zwracanej trasy, ponieważ mniejsza praca może prowadzić do innego wyniku.

Proponowane osobne usprawnienie to inicjalizacja `distances` / `g_score` jako `{start: 0.0}`, `previous` jako `{start: None}` oraz pobieranie brakującego kosztu jako nieskończoności podczas relaksacji, kontroli wpisów i sprawdzenia osiągalności. Można współdzielić stałą `inf` zamiast tworzyć wartość z tekstu w każdej iteracji. Koszt tworzenia słowników stałby się zależny od liczby odkrytych węzłów. Zachowanie ścisłego warunku poprawy, formatu kopca i reguły przerwania powinno zachować semantykę. Przed przyjęciem zmiany trzeba sprawdzić remisy, węzły nieosiągalne, start równy celowi, ponowne rozwinięcia A*, koszt przed zaokrągleniem i zachowanie wszystkich kryteriów. `dict.get` może zwiększyć koszt pętli, zwłaszcza gdy odwiedzany jest duży ułamek grafu. Zysk należy zmierzyć w oddzielnym pilotażu i przypisać do wersji implementacji. Usprawnienia nie wdrożono.

Instrumentacja produkcyjna i zakres głównej metryki pozostały bez zmian. Pierwotny CSV zachował SHA-256 `9cc116f827b7cefe207bde6e0ace466b5de2c09994db40058c0d7d4905cbd1f2`. Utworzone pliki to ten raport i osobny CSV profilowania.

## Testy backendu

`.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests` zakończyło się kodem 0. **291 testów i 48 podtestów zaliczono** w 1,15 s. Profilowanie wykonało ponadto parowane asercje zgodności wyniku z nieinstrumentowaną funkcją, sprawdzenie oczekiwanych liczników na grafach syntetycznych i asercje blokujące przygotowanie grafu wewnątrz zapytania ze współdzielonym kontekstem.
