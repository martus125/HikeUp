# HikeUp

HikeUp to aplikacja do planowania pieszych tras w Tatrach na podstawie grafu szlaków i punktów zainteresowania. Pozwala porównywać trasy według dystansu, czasu, podejść lub trudności i dopasować trasę do profilu użytkownika. Konto umożliwia zapis profilu oraz ulubionych tras.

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
