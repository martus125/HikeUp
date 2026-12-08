# Weryfikacja heurystyki A* w HikeUp

## Stan początkowy i odtworzenie problemu

Gałąź `research/algorithm-benchmarks`, commit bazowy `ba26a60505da364b3fd439159b26235bf1158d6f`. Przed zmianami status pokazywał 66 istniejących lokalnych usunięć w `.codex-tmp/pdf-reader/`. Polecenia testowe uruchomiono w Pythonie 3.12.9 z `.venv_new/Scripts/python.exe`. Lokalna migawka `backend/mapa/cala_mapa.json` ma 120 636 węzłów i 188 825 legalnych skierowanych łuków po zastosowaniu polityki dostępu.

Poprzednia wersja używała Haversine'a w km dla dystansu i 12·H w min dla czasu. Generator zaokrągla dystans krawędzi do czterech miejsc w km (`backend/scripts/generate_full_map.py:131–143`). Jeżeli zaokrągla w dół, koszt krótkiego połączenia może być mniejszy od oszacowania. Człon podejścia w koszcie czasu może być zerowy i wtedy występuje ten sam problem.

| Kryterium | Legalny łuk | Heurystyka przed zmianą | Koszt łuku |
|---|---|---:|---:|
| distance | `node/7575738696 → node/7575738697` | 0,05324999838977045 km | 0,0532 km |
| time | `node/7575738697 → node/7575738696` | 0,6389999806772454 min | 0,6384 min |

Na grafie skierowanym A, B, T przy szerokości 0° i długościach 0°, 0,00045°, 0,0009° przetestowano łuki A→B i B→T po 0,05 km oraz A→T o koszcie 0,10002 km, z zerowym podejściem. Przed poprawką Dijkstra zwrócił A→B→T o koszcie 0,1 km i 1,2 min, a A* zatrzymał się na A→T o koszcie 0,10002 km i 1,20024 min. Wszystkie wartości wyliczono z łuków przed zaokrągleniem wyniku. Na wejściu do B zachodzi 0,05 + h(B,T) > 0,10002, więc kopiec wybierał cel przed B.

## Rozwiązanie i uzasadnienie

Niech H(u,v) oznacza odległość wielkiego koła w km. Niech wₖ(u,v) oznacza istniejącą wagę legalnego łuku w zadanym kierunku. Dla dystansu jest to dystans z grafu, a dla czasu 12·d + A/10, gdzie A to podejście w metrach w kierunku danego łuku. W szczególności odwrócone przejście może mieć inny koszt czasu. Wymagany współczynnik spełnia:

```text
K_distance = min(1,  min_{legalne (u,v), H(u,v)>0} w_distance(u,v)/H(u,v))
K_time     = min(12, min_{legalne (u,v), H(u,v)>0} w_time(u,v)/H(u,v))
h_k(u,t)   = k_k · H(u,t), gdzie 0 ≤ k_k ≤ K_k
```

Dla każdego legalnego łuku nierówność trójkąta daje H(u,t) ≤ H(u,v) + H(v,t). Po pomnożeniu przez nieujemne kₖ i użyciu kₖ·H(u,v) ≤ wₖ(u,v) otrzymujemy hₖ(u,t) ≤ wₖ(u,v) + hₖ(v,t), czyli spójność. Ponieważ hₖ(t,t)=0, sumowanie nierówności wzdłuż dowolnej skierowanej ścieżki daje hₖ(u,t) ≤ jej koszt i tym samym dopuszczalność. Dla nieosiągalnego celu koszt jest nieskończony. Dla `elevation` i `difficulty` h=0, co daje spójność i dopuszczalność przy nieujemnych wagach.

Implementacja reprezentuje punkty przez wektory jednostkowe a,b. Równoważna postać H to 2·6371·atan2(‖a−b‖,‖a+b‖). Stosunek norm pozostaje użyteczny blisko zbieżności punktów i blisko antypodów. Południk ±180° i bieguny mają kanoniczne wektory. Dla dodatniej obliczonej odległości mianownik kalibracji to H_float + 10⁻⁸ km (10 µm), a końcowa skala zostaje przesunięta o jeden krok reprezentacji w stronę zera przez `math.nextafter`. Zapas ma pokryć błędy odległości, składania nierówności trójkąta i zaokrąglania ilorazu na badanej platformie. Formalny dowód powyżej dotyczy arytmetyki rzeczywistej. W arytmetyce zmiennoprzecinkowej zapas uzupełnia empiryczna kontrola wszystkich łuków i wybranych funkcji celu. Nie jest to dowód arytmetyki przedziałowej dla każdej biblioteki matematycznej, grafu i zakresu kosztów. Dla badanej migawki obliczone współczynniki są również mniejsze od minimów uzyskanych niezależnie przy użyciu dotychczasowej funkcji Haversine'a.

- Jeśli współrzędne końców dają ten sam wektor, odległość jest zerowa. Węzły mają identyczne oszacowanie do każdego celu i łuk nie ogranicza skali. Pusty zbiór dodatnich odległości zachowuje limit początkowy z korektą o jeden krok reprezentacji.
- Jeśli koszt legalnego łuku z dodatnią odległością wynosi zero, skala dla tego kryterium spada do zera. Wpływ na drugie kryterium zależy od jego własnej wagi.
- Brakujące, niefinitywne lub wychodzące poza zakres współrzędne węzła grafu wyłączają heurystykę geograficzną dla całego przygotowanego grafu. Wyzerowanie wyłącznie w takim węźle mogłoby naruszyć spójność łuku wchodzącego do niego. Stałe zero jest bezpiecznym przypadkiem wyszukiwania jednokosztowego.
- Przy gotowym kontekście kalibracja działa jednokrotnie przy budowie indeksów grafu i współdzieli wynik z kolejnymi zapytaniami. Bez kontekstu A* przygotowuje ją przy budowie grafu danego wywołania, tylko dla zapytań geograficznych. Koszt takiego wywołania obejmuje pełne przejście grafu, więc benchmark powinien używać wspólnego kontekstu.

| Kryterium | Minimum według pierwotnego wzoru bez zapasu | Skala faktycznie używana |
|---|---:|---:|
| distance | 0,8017447691380348 | 0,8017126305220311 |
| time | 9,62093722965642 min/km | 9,620551566264373 min/km |

Globalne minimum obniża oba oszacowania do ok. 80,17% początkowej skali. Zapas numeryczny obniża uzyskane minimum o ok. 0,004% względnie. Globalna skala zachowuje prosty dowód i daje użyteczną redukcję rozwinięć w zebranych próbach. Jeżeli w przyszłej migawce pojedynczy łuk wyzeruje skalę, bezpiecznym wariantem pozostaje h=0. Silniejsza heurystyka oparta na odległościach grafowych, np. z punktami orientacyjnymi i osobnymi odległościami w obu kierunkach, wymagałaby dodatkowych indeksów i oddzielnej walidacji.

## Zmodyfikowane pliki i wyniki testów

| Plik | Zakres |
|---|---|
| `backend/algorithms/heuristics.py` | `_unit_vector`, `_great_circle_km`, `prepare_astar_heuristic`, `heuristic`. Funkcje Haversine'a używane przez Greedy i sama heurystyka Greedy zachowują poprzednie działanie. |
| `backend/algorithms/astar.py` | `calculate_route` pobiera przygotowane dane z kontekstu albo kalibruje na lokalnym grafie. Kontrakt wyniku, koszt i sposób relaksacji pozostały takie same. |
| `backend/services/routing_context.py` | `RoutingContext`, `build_routing_context` przygotowują wektory i skale raz na graf. |
| `backend/tests/test_astar_heuristic.py` | 20 przypadków regresyjnych i brzegowych. |
| `backend/reports/ASTAR_HEURISTIC_VALIDATION.md` | Wyniki i uzasadnienie. |

Polecenie w obu przebiegach: `.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests`.

| Stan | Wynik |
|---|---|
| Przed zmianą | 222 testy, 46 podtestów zaliczonych, 1,05 s |
| Po zmianie | 242 testy, 46 podtestów zaliczonych, 1,14 s |

Nowy pakiet sprawdza poprzednie przeszacowanie oraz kolejność kopca prowadzącą do suboptymalnej trasy, nieujemność i zerowe oszacowanie celu, spójność, kryteria, kierunkowość i nieosiągalność, oba tryby wywołań, brakujące i błędne współrzędne, zerowy koszt oraz węzły zbieżne i antypodalne. Niezależny enumerator prostych ścieżek na małym grafie daje minimum do sprawdzenia obu algorytmów. Porównanie wykorzystuje rzeczywisty koszt łuków i dopuszcza remisy.

## Kontrola na rzeczywistym grafie

Dla wszystkich 188 825 skierowanych łuków zweryfikowano k·H_float(u,v) ≤ w(u,v). Liczba przekroczeń wyniosła **zero**. Maksymalne wartości reszty k·H_float−w to −8,02·10⁻⁹ km dla dystansu i −9,62·10⁻⁸ min dla czasu. Dla zerowej heurystyki maksymalne reszty wyniosły −0,002 dla `elevation` i −0,0444 dla `difficulty`. Dodatkowo dla 11 unikalnych celów próby sprawdzono bez tolerancji h(u,t)−(w(u,v)+h(v,t)) na wszystkich łukach. Było to 2 077 075 sprawdzeń na kryterium geograficzne. Przekroczeń było zero dla obu kryteriów, a maksymalne reszty to −2,03225·10⁻⁵ km i −2,43870·10⁻⁴ min.

### Dobór par

POI uporządkowano po ID, rozwiązano przez `resolve_routing_node` i zachowano pierwszy POI przypadający na dany węzeł. Niezależna pętla jednokosztowa na legalnych łukach wyznaczyła skierowaną osiągalność i dystanse. W trzech klasach dystansu [0,1), [1,5), [5,∞) km wybrano pary najbliższe zadanym dystansom odpowiednio 0,25/0,45/0,65/0,85, 1,5/2,5/3,5/4,5 i 6/9/12/16 km. Przy remisie decydowały ID POI startu i celu. Starty były odrębne, a par bez uwzględnienia kierunku nie powtarzano. Kryterium doboru nie zawierało wyniku A*.

| Para | Dystans doboru [km] | POI start | Węzeł start | POI cel | Węzeł cel |
|---:|---:|---|---|---|---|
|1|0,24920|node/1103562966|node/8709973240|node/460928124|node/460928132|
|2|0,45640|node/460928198|node/460928198|node/460928401|node/460928401|
|3|0,64270|node/460927985|node/460927985|node/3343362920|node/3343362920|
|4|0,86100|node/460928032|node/460928032|node/460928364|node/460928364|
|5|1,49260|way/358407058|node/10773670952|node/3633357479|node/5100098610|
|6|2,50150|node/9962071956|node/10032256349|way/358407058|node/10773670952|
|7|3,49660|node/1103563275|node/460928362|node/3343362920|node/3343362920|
|8|4,50450|node/460928364|node/460928364|node/3504634616|node/3653329333|
|9|6,00010|node/3504634616|node/3653329333|node/1103563275|node/460928362|
|10|8,98950|node/1853564156|node/1853564156|node/1878512558|node/460951730|
|11|12,00050|node/496805360|node/3699934544|node/1496151182|node/460951756|
|12|15,99710|node/1103336431|node/1103336431|node/321624794|node/11134971931|

### Wyniki porównania

Dla obu algorytmów sprawdzono skrajne węzły, obecność każdej kolejnej pary w indeksie legalnych łuków i sumę wag po odwróceniu danych wysokościowych dla odwrotnych kierunków. Pierwsze uruchomienie weryfikatora zatrzymało się na parze 10, ponieważ Python 3.12 sumuje floaty przez `sum` inaczej niż sekwencyjne dodawanie w algorytmach. W pobliżu granicy zaokrąglenia suma 8,9895 i akumulacja wyszukiwania dały różne zaokrąglenia do trzech miejsc. Powtórzenie oddzielnie sprawdziło zgodność pola API z sekwencyjną sumą i porównało koszty przed zaokrągleniem zarówno sekwencyjnie, jak i przez `math.fsum`, z tolerancją abs=10⁻¹⁰. Oczekiwane optimum pozostało takie samo.

Kolumny z licznikami i czasem podają **Dijkstra / A\***. Różnicę kosztu liczono jako A* minus Dijkstra przed zaokrągleniem. Jednostki kosztu to km, min albo jednostki umowne dla `elevation` i `difficulty`. Czas jest pojedynczym pomiarem diagnostycznym przy współdzielonym kontekście.

| Para | Kryterium | Koszt Dijkstry | Δ kosztu | Węzły D / A* | Łuki D / A* | Czas D / A* [ms] | Δ węzły / łuki / ms |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | distance | 0.2492000000 | 0 | 26 / 26 | 25 / 25 | 38.160 / 34.587 | 0 / 0 / -3.573 |
| 1 | time | 3.4444000000 | 0 | 26 / 26 | 25 / 25 | 34.216 / 33.376 | 0 / 0 / -0.840 |
| 1 | elevation | 7.0320000000 | 0 | 26 / 26 | 25 / 25 | 33.821 / 33.671 | 0 / 0 / -0.150 |
| 1 | difficulty | 135.0764000000 | 0 | 26 / 26 | 25 / 25 | 34.267 / 34.659 | 0 / 0 / 0.392 |
| 2 | distance | 0.4564000000 | 0 | 111 / 66 | 184 / 94 | 36.644 / 38.722 | -45 / -90 / 2.078 |
| 2 | time | 21.9738000000 | 0 | 628 / 309 | 1223 / 582 | 38.977 / 40.090 | -319 / -641 / 1.113 |
| 2 | elevation | 169.5340000000 | 0 | 2968 / 2968 | 5932 / 5932 | 47.063 / 51.198 | 0 / 0 / 4.135 |
| 2 | difficulty | 406.5878000000 | 0 | 275 / 275 | 513 / 513 | 37.189 / 37.352 | 0 / 0 / 0.163 |
| 3 | distance | 0.6427000000 | 0 | 286 / 114 | 449 / 153 | 39.368 / 36.199 | -172 / -296 / -3.169 |
| 3 | time | 15.3804000000 | 0 | 557 / 264 | 979 / 421 | 38.261 / 35.132 | -293 / -558 / -3.129 |
| 3 | elevation | 83.1070000000 | 0 | 1788 / 1788 | 3443 / 3443 | 45.054 / 45.887 | 0 / 0 / 0.833 |
| 3 | difficulty | 419.8374000000 | 0 | 473 / 473 | 811 / 811 | 38.047 / 38.322 | 0 / 0 / 0.275 |
| 4 | distance | 0.8610000000 | 0 | 139 / 103 | 201 / 129 | 34.600 / 35.189 | -36 / -72 / 0.589 |
| 4 | time | 27.3470000000 | 0 | 600 / 299 | 1127 / 523 | 57.189 / 32.008 | -301 / -604 / -25.181 |
| 4 | elevation | 178.7600000000 | 0 | 2764 / 2764 | 5484 / 5484 | 46.568 / 49.233 | 0 / 0 / 2.665 |
| 4 | difficulty | 636.6070000000 | 0 | 276 / 276 | 476 / 476 | 32.087 / 38.121 | 0 / 0 / 6.034 |
| 5 | distance | 1.4926000000 | 0 | 637 / 225 | 1284 / 456 | 36.527 / 37.824 | -412 / -828 / 1.297 |
| 5 | time | 23.1532000000 | 0 | 545 / 323 | 1098 / 653 | 39.855 / 38.947 | -222 / -445 / -0.908 |
| 5 | elevation | 67.2920000000 | 0 | 731 / 731 | 1473 / 1473 | 37.542 / 39.207 | 0 / 0 / 1.665 |
| 5 | difficulty | 389.0192000000 | 0 | 588 / 588 | 1185 / 1185 | 37.832 / 38.014 | 0 / 0 / 0.182 |
| 6 | distance | 2.5015000000 | 0 | 1436 / 610 | 2882 / 1223 | 39.402 / 39.976 | -826 / -1659 / 0.574 |
| 6 | time | 31.9700000000 | 0 | 1019 / 608 | 2043 / 1220 | 38.111 / 40.332 | -411 / -823 / 2.221 |
| 6 | elevation | 38.0620000000 | 0 | 789 / 789 | 1585 / 1585 | 38.532 / 40.790 | 0 / 0 / 2.258 |
| 6 | difficulty | 665.4250000000 | 0 | 1091 / 1091 | 2188 / 2188 | 41.874 / 41.908 | 0 / 0 / 0.034 |
| 7 | distance | 3.4966000000 | 0 | 2495 / 1109 | 4842 / 2118 | 42.220 / 43.265 | -1386 / -2724 / 1.045 |
| 7 | time | 87.3352000000 | 0 | 3702 / 2686 | 7259 / 5242 | 53.142 / 53.134 | -1016 / -2017 / -0.008 |
| 7 | elevation | 488.7260000000 | 0 | 14236 / 14236 | 29117 / 29117 | 105.714 / 108.312 | 0 / 0 / 2.598 |
| 7 | difficulty | 1977.0868000000 | 0 | 4402 / 4402 | 8666 / 8666 | 62.663 / 59.444 | 0 / 0 / -3.219 |
| 8 | distance | 4.5045000000 | 0 | 3476 / 1840 | 6795 / 3555 | 43.604 / 45.107 | -1636 / -3240 / 1.503 |
| 8 | time | 100.5720000000 | 0 | 4963 / 3684 | 9791 / 7223 | 64.898 / 61.556 | -1279 / -2568 / -3.342 |
| 8 | elevation | 510.2250000000 | 0 | 15201 / 15201 | 31060 / 31060 | 111.351 / 114.713 | 0 / 0 / 3.362 |
| 8 | difficulty | 2366.4626000000 | 0 | 6430 / 6430 | 12738 / 12738 | 70.551 / 72.015 | 0 / 0 / 1.464 |
| 9 | distance | 6.0001000000 | 0 | 4378 / 2500 | 8718 / 4998 | 51.051 / 47.928 | -1878 / -3720 / -3.123 |
| 9 | time | 139.2172000000 | 0 | 7877 / 4259 | 15806 / 8527 | 79.358 / 66.935 | -3618 / -7279 / -12.423 |
| 9 | elevation | 719.5520000000 | 0 | 19221 / 19221 | 39214 / 39214 | 137.537 / 141.849 | 0 / 0 / 4.312 |
| 9 | difficulty | 2544.0982000000 | 0 | 9570 / 9570 | 19154 / 19154 | 95.598 / 90.298 | 0 / 0 / -5.300 |
| 10 | distance | 8.9895000000 | 0 | 13027 / 3483 | 26772 / 7008 | 70.564 / 51.030 | -9544 / -19764 / -19.534 |
| 10 | time | 225.9168000000 | 0 | 15306 / 11869 | 31410 / 24528 | 116.284 / 114.142 | -3437 / -6882 / -2.142 |
| 10 | elevation | 1242.9990000000 | 0 | 20340 / 20340 | 41464 / 41464 | 144.898 / 144.555 | 0 / 0 / -0.343 |
| 10 | difficulty | 3657.1296000000 | 0 | 17378 / 17378 | 35591 / 35591 | 130.401 / 140.257 | 0 / 0 / 9.856 |
| 11 | distance | 12.0005000000 | 0 | 14850 / 6383 | 29901 / 12739 | 83.422 / 63.138 | -8467 / -17162 / -20.284 |
| 11 | time | 252.4832000000 | 0 | 21535 / 14895 | 43687 / 30341 | 151.204 / 132.720 | -6640 / -13346 / -18.484 |
| 11 | elevation | 1183.7560000000 | 0 | 24397 / 24397 | 49531 / 49531 | 164.492 / 170.365 | 0 / 0 / 5.873 |
| 11 | difficulty | 4259.3230000000 | 0 | 22220 / 22220 | 45088 / 45088 | 171.856 / 161.059 | 0 / 0 / -10.797 |
| 12 | distance | 15.9971000000 | 0 | 22916 / 14648 | 46395 / 29884 | 97.545 / 92.472 | -8268 / -16511 / -5.073 |
| 12 | time | 295.1802000000 | 0 | 22406 / 17252 | 45366 / 35219 | 154.016 / 155.866 | -5154 / -10147 / 1.850 |
| 12 | elevation | 1181.7810000000 | 0 | 21400 / 21400 | 43543 / 43543 | 146.650 / 154.539 | 0 / 0 / 7.889 |
| 12 | difficulty | 5071.9512000000 | 0 | 23743 / 23743 | 48062 / 48062 | 170.539 / 173.995 | 0 / 0 / 3.456 |

We wszystkich 48 porównaniach różnica kosztu obliczonego sekwencyjnie wyniosła zero. Niezależne sumowanie przez `math.fsum` również potwierdziło zgodność w zadanej tolerancji, a wszystkie ścieżki przeszły kontrolę kierunkowej ciągłości. Dla dystansu A* odwiedził 31107 węzłów wobec 63777 w Dijkstrze i obejrzał 62382 łuków wobec 128448. Dla czasu odpowiednio 56474 wobec 79164 i 114504 wobec 159814. Dla kryteriów z h=0 liczniki były takie same w każdej parze. Różnice pojedynczych czasów przejścia zależą od platformy i bieżącego obciążenia.

## Ograniczenia i gotowość

**A* jest gotowy do użycia w pierwszym badaniu na zweryfikowanej migawce.** Globalna skala zależy od najgorszego legalnego łuku. Nowa migawka wymaga ponownego zbudowania kontekstu i kontroli liczbowej. Kontekst odnosi się do danych grafu użytych przy jego tworzeniu, więc modyfikacja słowników po kalibracji może unieważnić wynik. Przyszłe dane z równoległymi legalnymi łukami wymagają osobnej kontroli rekonstrukcji kosztu, ponieważ kontrakt zachowuje sekwencje węzłów. Wyniki nie obejmują całości badania GPX ani powtarzanego benchmarku wydajności.
