# Weryfikacja personalizacji Custom HikeUp

## Stan początkowy

Gałąź `research/algorithm-benchmarks`, commit bazowy `79cb1d0dae1dfc2788acd2f411d50a1d72a0d43c`. Początkowy status zgłaszał 66 istniejących usunięć pod `.codex-tmp/pdf-reader/`. Raport A* jest dostępny w `backend/reports/ASTAR_HEURISTIC_VALIDATION.md`. Plik `RESEARCH_READINESS_AUDIT.md` nie był dostępny w bieżącym drzewie ani historii dostępnych referencji, więc wykorzystano ustalenia z wcześniejszego audytu w rozmowie i ponownie zweryfikowano aktualny kod. Użyto Pythona 3.12.9 z `.venv_new/Scripts/python.exe`. Sprawdzenie SHA-256 po pracy dało `55e823b1b3eefe13066b93c8c095b287a79e0190e75128f3c352bbfaab96c402` dla `cala_mapa.json` i `6956a1989c35988cca469e4dd310de7f60d76ff04a33e2f461186011fa119306` dla `graph_nodes.json`, zgodnie z poprzednim audytem.

W stanie początkowym `expert` i `senior` były aliasami, działały trzy własne limity, a ocena korzystała ze statystyk po zaokrągleniu. API liczyło bliskość schronisk bez listy obiektów, a sprawdzanie przejścia przez węzeł dotyczyło głównie wybranej trasy jednoetapowej. Zalogowany użytkownik nie miał jawnego wyłączenia Custom. W trybie ogólnym przekazana trasa bazowa mogła dostarczyć statystyki przy niedopasowanym kryterium. Punkty odniesienia to `get_limits` w `backend/models/experience_config.py`, `evaluate_route_profile` i `calculate_route` w `backend/algorithms/custom.py`, `calculate_route_totals` w `backend/algorithms/common.py` oraz `route` i `combine_route_legs` w `backend/routes/map_routes.py`.

## Profile i indywidualne limity

Parametry `EXPERIENCE_LIMITS` w `backend/models/experience_config.py` są założeniami projektowymi do porównań badawczych. Senior jest dobrowolnym wyborem łagodniejszej trasy. Wiek służy wyłącznie jako informacja zapisywana w profilu. Współczynniki utrzymują dotychczasowe wartości beginner i intermediate, obniżają kary od advanced do expert i podnoszą je w senior względem beginner. Odróżnia to wpływ preferowanej stromości, klasy i tempa od kontroli sztywnych limitów.

| Profil | Stok preferowany / maks. [%] | Maks. SAC | Podejścia [m] | Ciąg stromy [m] | Tempo [m/h] | Objazd preferowany / maks. | Kary stok / trudność / wysokość / nadmiar |
|---|---:|---:|---:|---:|---:|---:|---|
| beginner | 15 / 45 | 2 | 300 | 500 | 150 | 1,30 / 1,50 | 1,50 / 1,20 / 0,80 / 2,00 |
| intermediate | 25 / 70 | 4 | 700 | 1000 | 250 | 1,35 / 1,50 | 0,80 / 0,60 / 0,40 / 1,00 |
| advanced | 35 / 85 | 5 | 1200 | 1500 | 400 | 1,35 / 1,45 | 0,35 / 0,25 / 0,20 / 0,40 |
| expert | 50 / 100 | 6 | bez limitu | bez limitu | 600 | 1,35 / 1,45 | 0,20 / 0,15 / 0,10 / 0,25 |
| senior | 10 / 30 | 2 | 250 | 300 | 120 | 1,30 / 1,50 | 1,80 / 1,40 / 1,00 / 2,40 |

| Własny limit | Zakres | Rodzaj |
|---|---|---|
| `max_distance_km` | 0–1000 km, również wartości dziesiętne | Globalny |
| `max_time_min` | 0–14 400 min, całkowity | Globalny |
| `max_elevation_loss_m` | 0–10 000 m, całkowity | Globalny |
| `max_elevation_gain_m` | 1–10 000 m, całkowity | Globalny |
| `absolute_max_slope_percent` | 5–100%, całkowity | Lokalny i sprawdzany jako maksimum na całej trasie |
| `max_difficulty` | 1–6, całkowity | Lokalny i sprawdzany jako maksimum na całej trasie |

`validate_custom_limits`, `get_limits` oraz `profile_data` (`backend/validation.py`) stosują wspólną walidację, odrzucają nieznane klucze, błędne typy, NaN, infinity i wartości poza zakresem. Brak klucza pozostawia ustawienie profilu. Jawne zero w nowych polach jest aktywnym limitem. W profilu expert wewnętrzne zero wyłącza próg podejść i ciągu stromego, a dotychczasowy zakres własnego limitu podejść pozostaje dodatni. Własne limity zastępują odpowiedni parametr profilu. Gdy własna granica stoku spada poniżej preferowanej, preferowaną obcina się do granicy. Wyższa granica może poluzować warunek lokalny przy tej samej preferowanej stromości. Żądanie PUT z pominiętym `custom_limits` zachowuje zapisany obiekt przez `COALESCE`, a przekazany obiekt zastępuje cały poprzedni, więc `{}` usuwa wszystkie własne limity. Usunięcie pojedynczego pola w interfejsie polega na wyczyszczeniu pola i zapisaniu pozostałych.

`execute_schema`, `update_user_profile` i `get_user_profile` w `backend/database.py` korzystają z istniejących `VARCHAR` i `JSONB`, więc migracja schematu jest zbędna. Zapisane teksty expert i senior są teraz odczytywane jako odpowiadające im konfiguracje. Użytkownik uprzednio zapisany fizycznie jako advanced albo beginner zachowuje zapisany wybór; z tych danych nie da się ustalić wcześniejszej intencji. Sesja i profil są identyfikowane po zalogowanym właścicielu, tak jak wcześniej. Test zapisu i odczytu wykonał rzeczywiste funkcje SQL z zastępczym kursorem, bez serwera PostgreSQL.

## Wyszukiwanie i ocena

Dla odcinka o dystansie d w km, podejściu A i zejściu B w m oraz trudności q, ogólny szacowany czas to T = 12d + A/10 min. Wagi standardowe w `backend/algorithms/weights.py` (`edge_weight`, `estimate_hiking_time_minutes`) to d, T, A+10d i 100qd+A+T+10d odpowiednio dla distance, time, elevation i difficulty. Te same funkcje służą wyliczeniu kosztu raportowanego przez Custom. Wartość T jest sumowana do czasu widocznego w API i porównywana z własnym limitem czasu.

W `custom_hikeup_edge_weight` s oznacza stromość ograniczoną do technicznego pułapu, s₀ preferowany stok, q₀ maksymalną klasę profilu, v tempo podejścia, F=12d i E=60(A+0,3B)/v. Nadmiar xₛ to (s−s₀)/s₀ ograniczone do [0;1,5], a x_q to (q−q₀)/q₀ ograniczone do [0;1]. Wariant profilowy używa kosztu:

```text
w_profil = w · [1 + k_s(s/s₀)² + k_q(q/q₀)² + k_z E/max(F+E,1)
                   + k_x(xₛ²+x_q²)]
```

E odpowiada za ranking wariantu profilowego. Limit czasu korzysta z ogólnego T. Punktacja `evaluate_route_profile` sumuje maksymalnie 30 pkt za stok, 25 za trudność, 25 za podejścia, 10 za objazd i 10 za składnik schronisk. Dla wartości x ponad progiem L przyznaje w·max(0,1−(x−L)/max(L,1)), w ramach progu lub przy limicie wyłączonym pełne w. W zwykłej puli składnik schronisk ma wartość 10 poprzez wyłączenie bonusu krawędzi. O preferencji przesądza oddzielne wyszukiwanie przez węzeł. Nowe limity są oceniane jako warunki rekomendacji i zliczane w naruszeniach, zgodnie z istniejącą punktacją profilową.

1. `calculate_route` zachowuje optimum bazowe wybranego kryterium, oddzielną referencję najkrótszego dystansu, wariant wag profilowych i wyniki dla czterech kryteriów z lokalnym filtrem maksymalnej klasy i stoku. Przy aktywnym limicie zejść dodatkowe przeszukanie minimalizuje sumę zejść z tym samym filtrem. W testowym grafie wariant minimalizujący zejścia jest jedyną wykonalną trasą przy łącznych limitach dystansu i zejść. Niezależna enumeracja prostych ścieżek potwierdziła optimum dopuszczalne w tym przypadku. Globalnych limitów dystansu, czasu, podejść, zejść ani ciągu stromego nie zastępuje filtr krawędzi.
2. Kandydatów deduplikuje się po sekwencji węzłów. `calculate_route_totals(round_values=False)` i `evaluate_route_profile` używają wartości przed zaokrągleniem prezentacyjnym. Dla podstawowych twardych limitów `_exceeds` uwzględnia względną tolerancję 10⁻¹² na błędy float. `round_route_totals` zachowuje dotychczasowy format podsumowania. Techniczny pułap stromości używany do oceny wynosi 100%, a diagnostyka może zgłosić artefakt ponad pułapem.
3. Z kandydatów spełniających twarde ograniczenia i maksymalny współczynnik objazdu pierwszeństwo ma grupa w preferowanym objazdzie. Następnie wybór minimalizuje koszt bazowy, potem dystans. Preferowany stok pozostaje miękki. `recommended` może współistnieć z ostrzeżeniem o preferowanej stromości lub niekompletnych danych. Pola `constraint_checks` zwracają stan spełnienia, kod, limit, rzeczywistą wartość, wielkość przekroczenia, jednostkę i flagę pochodzenia z ustawień indywidualnych.
4. Przy pustej puli kandydatów rekomendowanych zachowano status `difficult_route`, z komunikatem o nieznalezieniu spełniającej wymogi trasy wśród analizowanych wariantów. Jeśli są kandydaci w maksymalnym objazdzie, wybór awaryjny działa wśród nich, w pozostałym przypadku bierze całą pulę. Minimalizuje liczbę naruszeń, maksymalizuje wynik dopasowania, potem minimalizuje maksymalną trudność, stok, podejście i koszt. Brak drogi w grafie zwraca `None` dla algorytmu i dotychczasowe 404 API, jeśli nie ma żadnego wyniku.
5. `combine_route_legs` ocenia niezaokrąglone statystyki całej połączonej trasy, w tym stromy ciąg na styku etapów i objazd względem sumy najkrótszych etapów. Zwraca źródła według etapu i sumę liczebności pul. Jeżeli suma przekroczy limit, wynik ma status awaryjny. Obecna architektura wybiera etapy niezależnie i nie przeszukuje ponownie kombinacji różnych tras etapów.

## Schroniska, API i interfejs

`list_shelters_near_route` w `backend/algorithms/common.py` zwraca unikatowe POI w obrębie 350 m od polilinii z węzłów, zachowując istniejący licznik przez `count_shelters_near_route`. `map_shelters` i `visited_shelters` w Custom mapują POI na węzły szlaku przez istniejący `resolve_routing_node` i sprawdzają obecność węzła w ścieżce. API zwraca tablice `nearby_shelters` z ID i nazwą oraz `visited_shelters` z ID, nazwą i `routing_node_id` dla każdego algorytmu, także na całej trasie wieloetapowej. Dwa POI mogą współdzielić węzeł. Istniejący `shelters_visited_count` nadal liczy unikalne węzły, a lista deduplikuje ID POI.

Dla preferencji Custom zachowuje sprawdzenie wariantu podstawowego i dwóch nóg przez każdy przypisany węzeł. Obowiązują dotychczasowe progi 10% dystansu, 15% czasu i równolegle 20 min, 100 m podejścia, ograniczenie objazdu i brak pogorszenia maksymalnej klasy lub stoku. Po złączeniu nóg wariant musi przejść kontrolę wszystkich ustawionych limitów indywidualnych. Jeśli podstawowa trasa już jest awaryjna z powodu ograniczeń profilu, schroniskowa może zachować status awaryjny tylko przy dopuszczalnym dodatkowym wysiłku i bez nowych rodzajów naruszeń profilu. Sama obecność schroniska na trasie, która nie spełnia indywidualnych wymogów, pozostaje informacją o odwiedzinach. W wynikach API flaga dopasowania preferencji jest sprawdzana po połączeniu etapów.

`POST /api/route` akceptuje opcjonalne logiczne `personalization_enabled:false` i pomija wtedy wczytanie profilu. Jawne `criterion` obowiązuje nadal, a przy jego braku stosowane jest `time`. Goście pozostają w trybie ogólnym. W Pythonie należy wywołać `custom.calculate_route(nodes, edges, start, end, criterion="time", routing_context=context, personalization_enabled=False)`. Tryb ogólny zwraca optimum bazowe i pomija profil oraz preferencję. API może przekazać wynik Dijkstry dla tego samego etapu, ze znacznikiem tożsamości kontekstu. Custom sprawdza algorytm, kryterium, końce, kontekst i ciągłość. Referencję bez takiego pochodzenia oblicza na nowo, a statystyki wybranej ścieżki przelicza zawsze.

`frontend/src/App.jsx` zachowuje istniejący formularz i dodaje profile, pola z jednostkami oraz stan wyłączenia personalizacji. `frontend/src/api/hikeupApi.js` przekazuje przełącznik. `frontend/src/components/PlannerPanel.jsx` pokazuje stan ograniczeń, wartości i przekroczenia, nazwy odwiedzonych schronisk oraz osobny komunikat awaryjny. Zapis i odczyt ulubionych korzystają z dotychczasowego kontraktu geometrii.

## Weryfikacja automatyczna

| Etap | Wynik |
|---|---|
| Stan początkowy | 242 przypadki i 46 podtestów zaliczone w 1,05 s |
| Zmiana profili, pierwsze uruchomienie | 239 przypadków zaliczonych, 1 błąd, 48 podtestów. Test integracyjny oczekiwał poprzedniej wartości maks. SAC 6 dla advanced. Nowa jawna specyfikacja wymaga 5. |
| Po zmianie oczekiwania zgodnie z profilem i kolejnych etapach | 240 przypadków i 48 podtestów zaliczonych przed dodaniem pakietu personalizacji |
| Wynik końcowy | **274 przypadki i 48 podtestów zaliczone w 1,26 s** |
| Frontend | `npm.cmd --prefix frontend run lint` oraz `npm.cmd --prefix frontend run build` zakończone powodzeniem |

Backend uruchamiano poleceniem `.venv_new/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests`. Dwa przypadki odrzucenia expert/senior usunięto z parametrów testu nieprawidłowego wejścia, zastępując je kontrolą przyjęcia pięciu profili. Dawny test bez limitów zachowano dla expert zgodnie z nową tabelą. Nowy pakiet testuje wartości sześciu limitów, precyzję, zakresy, alternatywę z niezależnym minimum, powtarzalność, przypadki bez połączenia, odczyt i zapis ustawień z pominięciem oraz czyszczeniem kluczy, błędną referencję, niezależność trybu ogólnego od sesji, wieloetapowe limity oraz listy pobliskich i odwiedzonych schronisk. Istniejące testy sprawdzają mały objazd, limity wysiłku, nieaktywne schroniska i regresje Dijkstry, A* oraz Greedy.

## Diagnostyka na rzeczywistym grafie

Wybrano pięć spośród wcześniej zdefiniowanych par z raportu A*, kierując się ich skalą i topografią. Przypadki obejmują krótkie strome przejścia, start przy schronisku, odcinek z alternatywnymi przejściami i długą trasę. Wszystkie przebiegi obliczono dla `time` na jednym wczytanym `RoutingContext`, bez przekazywania wyniku Dijkstry do Custom. Dla każdej z pięciu par tryb ogólny Custom zwrócił tę samą ścieżkę i koszt raportowany co Dijkstra.

| ID | Węzeł start | Węzeł cel | Charakter pary |
|---:|---|---|---|
| 1 | node/8709973240 | node/460928132 | Zmarzłe Czuby → Zmarzła Przełęcz, krótki stromy odcinek |
| 2 | node/460928198 | node/460928401 | Kozia Przełęcz → Kozi Wierch, strome podejście |
| 3 | node/10773670952 | node/5100098610 | Murowaniec → Przełęcz między Kopami, schronisko na starcie |
| 4 | node/460928364 | node/3653329333 | Kozia Przełęcz Wyżnia → Skrajna Przełęcz, wariant o mniejszym maksymalnym stoku |
| 5 | node/1103336431 | node/11134971931 | Nosalowa Przełęcz → Pośredni Wodogrzmot, długa trasa |

`off` to Custom w trybie ogólnym. `own` to intermediate z dystansem ≤4,5 km, czasem ≤90 min i zejściami ≤400 m. `hut` to intermediate z preferencją schronisk. Źródła kandydatów: B – optimum bazowe, D – najkrótsza referencja, P – koszt profilowy, Ct/Cq/Cd/Ca – kryteria z filtrem profilu (czas/trudność/dystans/podejścia), Cs – minimum zejść z filtrem, S – przez schronisko. Kody naruszeń są takie jak w API. `max_slope_exceeded` dotyczy preferowanego stoku.

| Para | Wariant | km | min | +m | −m | Stok maks. % | SAC maks. | Koszt [min] | Status | Punkty | Źródło | Kandydaci | Odwiedzone ID | Naruszenia |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---:|---|---|
| 1 | Dijkstra | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | bazowa | - | - | - | - | - |
| 1 | off | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | unpersonalized | - | - | - | - | - |
| 1 | beginner | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | difficult_route | 45.0 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 1 | intermediate | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | difficult_route | 63.8 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 1 | advanced | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | difficult_route | 70.0 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded |
| 1 | expert | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | recommended | 72.0 | B, D, P, Ct, Cq, Cd, Ca | 1 | - | max_slope_exceeded |
| 1 | senior | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | difficult_route | 45.0 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 1 | own | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | difficult_route | 63.8 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 1 | hut | 0.25 | 3.44 | 4.54 | 162.91 | 96.62 | 5.0 | 3.444 | difficult_route | 63.8 | B, D, P | 8 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 2 | Dijkstra | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | bazowa | - | - | - | - | - |
| 2 | off | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | unpersonalized | - | - | - | - | - |
| 2 | beginner | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | difficult_route | 45.0 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 2 | intermediate | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | difficult_route | 63.8 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 2 | advanced | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | recommended | 70.0 | B, D, P, Ct, Cq, Cd, Ca | 1 | - | max_slope_exceeded |
| 2 | expert | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | recommended | 81.3 | B, D, P, Ct, Cq, Cd, Ca | 1 | - | max_slope_exceeded |
| 2 | senior | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | difficult_route | 45.0 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, steep_section_exceeded |
| 2 | own | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | difficult_route | 63.8 | B, D, P | 1 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 2 | hut | 0.46 | 21.97 | 164.97 | 0.0 | 81.11 | 5.0 | 21.974 | difficult_route | 63.8 | B, D, P | 8 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 3 | Dijkstra | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | bazowa | - | - | - | way/358407058 | - |
| 3 | off | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | unpersonalized | - | - | - | way/358407058 | - |
| 3 | beginner | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | recommended | 70.0 | B, D, P, Ct, Cq, Cd | 2 | way/358407058 | max_slope_exceeded |
| 3 | intermediate | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | recommended | 83.1 | B, D, P, Ct, Cq, Cd | 2 | way/358407058 | max_slope_exceeded |
| 3 | advanced | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | recommended | 96.5 | B, D, P, Ct, Cq, Cd | 2 | way/358407058 | max_slope_exceeded |
| 3 | expert | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | recommended | 100.0 | B, D, P, Ct, Cq, Cd | 2 | way/358407058 | - |
| 3 | senior | 1.51 | 23.31 | 52.22 | 101.83 | 39.05 | 2.0 | 23.308 | difficult_route | 70.0 | P | 2 | way/358407058 | max_slope_exceeded, absolute_max_slope_exceeded |
| 3 | own | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | recommended | 83.1 | B, D, P, Ct, Cq, Cd, Cs | 2 | way/358407058 | max_slope_exceeded |
| 3 | hut | 1.49 | 23.15 | 52.42 | 101.83 | 39.05 | 2.0 | 23.153 | recommended | 83.1 | B, D, P, Ct, Cq, Cd | 5 | way/358407058 | max_slope_exceeded |
| 4 | Dijkstra | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | bazowa | - | - | - | - | - |
| 4 | off | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | unpersonalized | - | - | - | - | - |
| 4 | beginner | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | difficult_route | 31.2 | B, D | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded |
| 4 | intermediate | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | difficult_route | 63.8 | B, D | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 4 | advanced | 5.16 | 111.09 | 492.21 | 642.23 | 81.63 | 5.0 | 111.091 | recommended | 70.0 | Ct, Cq, Cd, Ca | 3 | - | max_slope_exceeded |
| 4 | expert | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | recommended | 77.0 | B, D, P, Ct, Cd, Ca | 2 | - | max_slope_exceeded |
| 4 | senior | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | difficult_route | 23.5 | B, D | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded, steep_section_exceeded |
| 4 | own | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | difficult_route | 63.8 | B, D | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, max_distance_exceeded, max_time_exceeded, max_elevation_loss_exceeded |
| 4 | hut | 4.5 | 100.57 | 465.18 | 558.4 | 88.33 | 5.0 | 100.572 | difficult_route | 63.8 | B, D | 9 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded |
| 5 | Dijkstra | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | bazowa | - | - | - | - | - |
| 5 | off | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | unpersonalized | - | - | - | - | - |
| 5 | beginner | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | difficult_route | 20.0 | B, P | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded |
| 5 | intermediate | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | difficult_route | 52.3 | B, P | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded |
| 5 | advanced | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | recommended | 70.0 | B, P, Ct, Cq, Ca | 3 | - | max_slope_exceeded |
| 5 | expert | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | recommended | 86.3 | B, P, Ct, Cq, Ca | 2 | - | max_slope_exceeded |
| 5 | senior | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | difficult_route | 20.0 | B, P | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded, steep_section_exceeded |
| 5 | own | 16.09 | 295.18 | 1020.87 | 1148.65 | 72.78 | 5.0 | 295.18 | difficult_route | 52.3 | B, P | 2 | - | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded, max_distance_exceeded, max_time_exceeded, max_elevation_loss_exceeded |
| 5 | hut | 16.25 | 297.47 | 1024.93 | 1152.85 | 72.78 | 5.0 | 297.465 | difficult_route | 52.1 | S | 9 | way/358407058 | max_slope_exceeded, absolute_max_slope_exceeded, max_difficulty_exceeded, elevation_gain_exceeded |

Przekroczenia nowych limitów w przebiegu `own`, z dokładnością zapisu diagnostycznego:

| Para | Miara | Wartość | Limit | Przekroczenie |
|---:|---|---:|---:|---:|
| 4 | Dystans [km] | 4.50450000 | 4.5 | 0.00450000 |
| 4 | Czas [min] | 100.57200000 | 90 | 10.57200000 |
| 4 | Zejścia [m] | 558.40000000 | 400 | 158.40000000 |
| 5 | Dystans [km] | 16.09110000 | 4.5 | 11.59110000 |
| 5 | Czas [min] | 295.18020000 | 90 | 205.18020000 |
| 5 | Zejścia [m] | 1148.65000000 | 400 | 748.65000000 |

Na parze 4 wariant advanced zmniejszył maksymalny stok z 88,33% do 81,63% kosztem wzrostu czasu z 100,57 do 111,09 min, mieszcząc się w twardym limicie 85%. Para 4 z dystansem prezentowanym jako 4,50 km ujawniła przekroczenie limitu 4,5 km przed zaokrągleniem. Na parze 3 preferencja schroniska utrzymała Murowaniec, który był już na starcie. Na parze 5 preferencja znalazła przejście przez Murowaniec z nieco większym czasem. Wynik pozostał awaryjny w związku z istniejącymi naruszeniami profilu intermediate. To obserwacje diagnostyczne, a nie oszacowanie efektu personalizacji dla populacji tras.

## Zmodyfikowane pliki i gotowość

| Plik | Zakres |
|---|---|
| `backend/models/experience_config.py` | `EXPERIENCE_LIMITS`, `validate_custom_limits`, `get_limits` |
| `backend/validation.py` | `profile_data`, `route_input` |
| `backend/database.py` | Odczyt identyfikatora profilu w `verify_user`, `get_user_profile` i `find_auth_session` |
| `backend/algorithms/common.py` | `list_shelters_near_route`, `count_shelters_near_route`, `calculate_route_totals`, `round_route_totals` |
| `backend/algorithms/custom.py` | `calculate_route`, `evaluate_route_profile`, funkcje mapowania i identyfikacji wizyt oraz kontroli indywidualnych limitów |
| `backend/routes/map_routes.py` | `route`, `combine_route_legs` |
| `backend/tests/test_custom_personalization.py` | Nowy pakiet testów jednostkowych i integracyjnych |
| `backend/tests/test_api_validation.py`, `backend/tests/test_routing_algorithms.py` | Dostosowanie testów do nowych identyfikatorów i limitów advanced/expert |
| `frontend/src/App.jsx`, `frontend/src/api/hikeupApi.js`, `frontend/src/components/PlannerPanel.jsx` | Formularz, opcja wyłączenia Custom i prezentacja wyniku |
| `backend/reports/CUSTOM_PERSONALIZATION_VALIDATION.md` | Niniejsza dokumentacja |

**Custom jest gotowy do pilotażu i do porównania pięciu konfiguracji w badaniu personalizacji na aktualnym grafie.** Przy interpretacji należy uwzględnić, że skończona pula nie gwarantuje znalezienia wykonalnej ścieżki ani globalnego optimum z kilkoma limitami. Trudność zastępcza i stromość oszacowana z DEM ograniczają znaczenie terminu „rekomendowana”. Etapy dobierane niezależnie i alternatywy schroniskowe z dwiema lokalnie optymalnymi nogami mogą pominąć inną kombinację. Dla przyszłego grafu z równoległymi legalnymi łukami wspólna rekonstrukcja po ID węzłów wymaga osobnego sprawdzenia. Rozbudowę o wyszukiwanie z ograniczeniami zasobów warto rozważyć dopiero, gdy próba pokaże systematyczne pomijanie użytecznych tras. Walidacja interfejsu objęła lint i build, a walidacja zapisu izolowany test kursora. Testy przeglądarkowe i rzeczywistego PostgreSQL pozostają poza tym przebiegiem.
