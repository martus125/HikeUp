# Narzędzia badawcze HikeUp

`01_route_comparison/` zawiera konfigurację porównania z Mapy.com. `scripts/` zawiera polecenia, a `tests/` automatyczną walidację na danych syntetycznych. Katalogi `02_personalization/`, `03_performance/` i `04_api_tests/` są przygotowane na osobne badania.

Z katalogu głównego repozytorium uruchom w PowerShell:

```powershell
$py = ".venv_new/Scripts/python.exe"
& $py -m pip install -r research/requirements.txt
& $py -B research/scripts/find_poi.py "Zmarzła Przełęcz"
notepad research/01_route_comparison/scenarios.csv
$run = & $py -B research/scripts/run_route_comparison.py --scenario demo-zmarzle
& $py -B research/scripts/compare_geometry.py $run
& $py -B research/scripts/generate_reports.py $run
& $py -B research/scripts/generate_maps.py $run
& $py -B -m pytest -p no:cacheprovider -q research/tests backend/tests
```

Demonstracja wyznaczy osiem tras HikeUp. Wyniki porównania wskażą brak referencji do czasu ręcznego dodania GPX. Szczegółowa instrukcja konfiguracji, ręcznego importu i uruchomienia wszystkich scenariuszy jest w [instrukcji badania I](01_route_comparison/README.md).
