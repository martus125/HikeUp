# Model kosztów i personalizacji

Opis profili użytkownika, wag odcinków, modelu czasu przejścia i ograniczeń danych, z których korzystają algorytmy w `backend/algorithms/`.

## Personalizacja tras

Opcja „Uwzględnij profil” włącza personalizację algorytmu Custom.

| Parametr | Początkujący (`beginner`) | Średniozaawansowany (`intermediate`) | Zaawansowany (`advanced`) |
| --- | ---: | ---: | ---: |
| Preferowane nachylenie (%) | 15 | 25 | 35 |
| Maksymalne nachylenie (%) | 40 | 65 | 100 |
| Maksymalna trudność SAC (1–6) | 2 | 4 | 6 |
| Maksymalna suma podejść (m) | 400 | 800 | 1500 |
| Maksymalna długość ciągłego stromego odcinka (m) | 500 | 1000 | 2000 |
| Tempo podejścia (m/h) | 200 | 350 | 500 |

Odcinek jest liczony jako stromy, gdy jego nachylenie przekracza preferowany próg profilu. Preferowany próg nie jest osobnym limitem, bo pojedynczy stromy odcinek występuje na prawie każdej tatrzańskiej trasie (połowa długości szlaków ma nachylenie powyżej 11%, 10% powyżej 35%). Działa przez karę w koszcie wyszukiwania kandydatów i przez limit długości ciągłego stromego odcinka. Przy sprawdzaniu limitu maksymalnego Custom ogranicza oceniane nachylenie do 100%. Surowe wartości z grafu nadal są raportowane, a odczyty powyżej 100% są oznaczane w ocenie profilu. Tempo podejścia wpływa na koszt wyszukiwania kandydatów Custom. Dla tej samej ścieżki raportowany czas i limit czasu korzystają ze wspólnego modelu wszystkich algorytmów.

Możesz ustawić własne limity dystansu, czasu, sumy zejść, sumy podejść, nachylenia i trudności. Mają pierwszeństwo i pozostają zapisane po zmianie poziomu doświadczenia. Wyczyszczenie pola i zapis przywracają domyślne zachowanie dla tego limitu. Gdy wśród ocenionych kandydatów brakuje trasy spełniającej ograniczenia, Custom pokazuje wariant awaryjny z przekroczonymi limitami.

## Koszty tras i jakość danych

Dla skierowanego odcinka `d` oznacza dystans poziomy w km, `A` podejście w metrach, `D` zejście w metrach, a `p` bezwzględne wygładzone nachylenie w procentach. Koszt trasy jest sumą wag odcinków.

| Kryterium | Waga odcinka |
|---|---|
| Dystans (`distance`) | `d` |
| Czas przejścia (`time`) | `T = 12d + 0,1A + D/30` dla `p > 100 × tan(12°)`, w pozostałych przypadkach `T = 12d + 0,1A`. Jednostką jest minuta. |
| Podejścia i dystans (`elevation`) | `A + 10d` |
| Trudność (`difficulty`) | `100 × SAC_koszt × d + A + T + 10d` |

W kryterium Trudność współczynniki tworzą koszt złożony. Dijkstra i A* minimalizują wybraną sumę w grafie. Greedy kieruje wyszukiwaniem według odległości do celu, a kryterium służy do oceny uzyskanej ścieżki. Custom z profilem używa też miękkich kar wysiłku do generowania kandydatów i uwzględnia ograniczenia przy wyborze. Custom bez profilu korzysta z rozwiązania Dijkstry.

Model `naismith-langmuir-steep-descent-v1` przyjmuje 5 km/h po płaskim i 600 m podejścia na godzinę. Z reguły Langmuira stosujemy dodatnią poprawkę 10 min na 300 m pionowego zejścia o nachyleniu ponad 12°. Dla łagodniejszych zejść pozostaje bazowe tempo. Czasy ogólne, limity i warianty przez schroniska używają tego samego modelu. Po odwróceniu kierunku łuku podejście i zejście zamieniają się miejscami. Pole `time_min` w istniejącym pliku grafu pochodzi z poprzedniego przeliczenia. Routing wyznacza czas ze skierowanych odcinków przy każdym obliczeniu. Ulubione zapisane wcześniej mogą zawierać historyczny czas, a ponowne przeliczenie stosuje bieżący model. [Fritz, Carver i See, *New GIS Approaches to Wild Land Mapping in Europe*, opis reguły Naismitha i poprawek Langmuira](https://research.fs.usda.gov/download/treesearch/21935.pdf)

Dane wysokościowe pochodzą z Copernicus GLO-90 o rozdzielczości 90 m. Nachylenie jest wygładzane w oknie 180 m wzdłuż drogi. Krótkie progi terenowe mogą zniknąć w wygładzeniu, a szacunek czasu nie obejmuje postojów, warunków pogodowych ani osobnej korekty za ekspozycję lub łańcuchy. Wysokość węzła to wartość komórki modelu, w której leży. [Copernicus DEM w AWS Open Data](https://registry.opendata.aws/copernicus-dem/)

`SAC_koszt` jest znaną wartością SAC albo parametrem `q` dla nieznanej trudności. Domyślne `q=6` służy do obliczania kosztów i konserwatywnego wyboru kandydatów. Nieznane odcinki pozostają dostępne do wyszukiwania. Maksimum i średnia trudności są liczone z potwierdzonych danych. Wynik podaje też długość i procent trasy bez potwierdzonego SAC. Limit trudności ma status spełniony, przekroczony albo niezweryfikowany. Przebiegi badawcze mogą ustawić `HIKEUP_UNKNOWN_SAC_COST` na `2`, `4` lub `6` przed startem procesu.

## Dostępność odcinków

Graf obejmuje ścieżki, drogi lokalne i wszystkie odcinki znakowanych szlaków z OpenStreetMap. Odcinki zamknięte (`closed`, `access=no` bez zgody dla pieszych, budowa) są wykluczone. Okresowe zamknięcia (`seasonal`, tagi `*:conditional`, `opening_hours`) nie wykluczają odcinka, bo planer nie zna daty wyjścia ani bieżących komunikatów. Trasa, która z nich korzysta, dostaje ostrzeżenie z długością takich odcinków (`seasonal_restriction_distance_km`) i link do [oficjalnego komunikatu TPN](https://tpn.gov.pl/komunikat-turystyczny#zamkniete-szlaki).

Punkty z listy są przypisane do najbliższego węzła największej spójnej części grafu. Punkt dalej niż 100 m od tej sieci nie jest pokazywany.
