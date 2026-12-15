"""Odczyt i zapis plików JSON, także skompresowanych gzip (rozszerzenie ``.gz``)."""
import gzip
import io
import json
import os
from pathlib import Path


def read_json(path):
    path = Path(path)
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as file:
            return json.load(file)
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json(path, data, indent=2):
    """Zapisuje atomowo: najpierw plik tymczasowy, potem podmiana.

    Plik ``.gz`` jest zapisywany bez wcięć i z zerowym czasem w nagłówku gzip,
    dzięki czemu te same dane dają zawsze identyczny plik (i jego skrót SHA-256).
    """
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")

    if path.suffix == ".gz":
        with temporary.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as packed:
            with io.TextIOWrapper(packed, encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    else:
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=indent)

    os.replace(temporary, path)
