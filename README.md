# HikeUp

HikeUp to aplikacja do planowania pieszych tras w Tatrach na podstawie grafu szlaków i punktów zainteresowania. Pozwala porównywać trasy według dystansu, czasu, podejść lub trudności i dopasować trasę do profilu użytkownika. Konto umożliwia zapis profilu oraz ulubionych tras.

Planer pomija odcinki oznaczone jako sezonowe lub z warunkami dostępu, niezależnie od daty. Dane OSM nie potwierdzają bieżącego otwarcia szlaków.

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

Odcinek jest liczony jako stromy, gdy jego nachylenie przekracza preferowany próg profilu. Przy sprawdzaniu limitu maksymalnego Custom ogranicza oceniane nachylenie do 100%. Surowe wartości z grafu nadal są raportowane, a odczyty powyżej 100% są oznaczane w ocenie profilu. Tempo podejścia wpływa na koszt wyszukiwania kandydatów Custom. Dla tej samej ścieżki raportowany czas i limit czasu korzystają ze wspólnego modelu wszystkich algorytmów.

Możesz ustawić własne limity dystansu, czasu, sumy zejść, sumy podejść, nachylenia i trudności. Mają pierwszeństwo i pozostają zapisane po zmianie poziomu doświadczenia. Wyczyszczenie pola i zapis przywracają domyślne zachowanie dla tego limitu. Gdy wśród ocenionych kandydatów brakuje trasy spełniającej ograniczenia, Custom pokazuje wariant awaryjny z przekroczonymi limitami.

Odczyt zapisanych profili mapuje `expert` na `advanced` i `senior` na `beginner` z zachowaniem własnych limitów i preferencji. Zapis profilu używa bieżących identyfikatorów. Istniejący schemat bazy obsługuje te wartości bez migracji.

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

Dane wysokościowe pochodzą z Copernicus GLO-90 o rozdzielczości 90 m. Nachylenie jest wygładzane w oknie 180 m wzdłuż drogi. Krótkie progi terenowe mogą zniknąć w wygładzeniu, a szacunek czasu nie obejmuje postojów, warunków pogodowych ani osobnej korekty za ekspozycję lub łańcuchy. [Open-Meteo Elevation API](https://open-meteo.com/en/docs/elevation-api)

`SAC_koszt` jest znaną wartością SAC albo parametrem `q` dla nieznanej trudności. Domyślne `q=6` służy do obliczania kosztów i konserwatywnego wyboru kandydatów. Nieznane odcinki pozostają dostępne do wyszukiwania. Maksimum i średnia trudności są liczone z potwierdzonych danych. Wynik podaje też długość i procent trasy bez potwierdzonego SAC. Limit trudności ma status spełniony, przekroczony albo niezweryfikowany. Przebiegi badawcze mogą ustawić `HIKEUP_UNKNOWN_SAC_COST` na `2`, `4` lub `6` przed startem procesu.

## Architektura

| Katalog | Odpowiedzialność |
| --- | --- |
| `frontend/` | Interfejs planera w React, mapa Leaflet i komunikacja z API Flask. Vite obsługuje uruchamianie lokalne i budowanie. |
| `backend/` | API w Pythonie, dane mapowe w `mapa/`, algorytmy Dijkstra, A*, Greedy i Custom w `algorithms/`. PostgreSQL przechowuje dane kont, sesji, profili i ulubionych tras. |
| `research/` | Narzędzia do porównania tras HikeUp z trasami referencyjnymi, konfiguracja scenariuszy, testy i instrukcje. |

## Uruchomienie lokalne

Użyj Pythona 3.12, Node.js 24 lub nowszego, npm i lokalnej bazy PostgreSQL. Polecenia są przeznaczone dla PowerShell i zaczynają się w katalogu głównym repozytorium. Jeśli brakuje środowiska `.venv_new`, utwórz je poleceniem `py -3.12 -m venv .venv_new`.

```powershell
& ./.venv_new/Scripts/python.exe -m pip install -r backend/requirements.txt
if (-not (Test-Path backend/.env)) {
    Copy-Item backend/.env.example backend/.env
}
```

W `backend/.env` ustaw `DATABASE_URL` z danymi dostępowymi do lokalnej bazy. Jeśli zmienna o tej samej nazwie istnieje w powłoce, upewnij się, że także wskazuje lokalną bazę. Backend inicjalizuje tabele przy starcie.

```powershell
Set-Location backend
& ../.venv_new/Scripts/python.exe app.py
```

W drugim terminalu, z katalogu głównego repozytorium:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Otwórz `http://localhost:5173`. Frontend w trybie deweloperskim korzysta domyślnie z `http://localhost:5000`. Inny adres API możesz ustawić jako `VITE_API_URL` w lokalnym pliku `frontend/.env` według `frontend/.env.example`. Jeżeli zmienisz adres frontendu, wpisz go w `FRONTEND_ORIGINS` po stronie backendu.

## Testy i build

Z katalogu głównego, po instalacji pakietów frontendu:

```powershell
$py = './.venv_new/Scripts/python.exe'
& $py -m pip install -r backend/requirements-dev.txt -r research/requirements.txt
& $py -B -m pytest -p no:cacheprovider -q backend/tests research/tests
Set-Location frontend
npm run lint
npm run build
```

Testy backendu blokują rzeczywiste połączenia z bazą. Testy badawcze używają danych syntetycznych.

## Badania

1. Zainstaluj osobne zależności narzędzi z `research/requirements.txt`.
2. Skonfiguruj scenariusze i dodaj referencyjne pliki GPX oraz ich metadane według [instrukcji badania I](research/01_route_comparison/README.md).
3. Uruchom wyznaczanie tras, porównanie geometrii oraz generowanie tabel, wykresów i map zgodnie z instrukcją. Archiwizuj cały katalog `research/01_route_comparison/results/<run_id>/` razem z manifestem i kopiami danych wejściowych. Katalogi poszczególnych przebiegów są ignorowane przez Git.

Opis narzędzi znajdziesz w [research/README.md](research/README.md), a dotychczasowe ustalenia w [raporcie walidacji narzędzi](research/RESEARCH_TOOLS_VALIDATION.md) i [raportach backendu](backend/reports).

Skrypty przygotowania danych mapowych mają oddzielne wymagania. Generatory w `backend/mapa/` używają OSMnx i pandas, `fill_elevations_from_api.py` używa Requests, a audyt i kuracja dostępu korzystają z NumPy, Shapely i pyproj. Uruchomienie aplikacji, testów i porównania tras korzysta z istniejących danych mapowych.
