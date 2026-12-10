"""Shared configuration and file formats for the route comparison."""
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "research" / "01_route_comparison"
sys.path.insert(0, str(ROOT / "backend"))

BUFFERS = (25, 50, 100)
CRITERIA = ("distance", "time", "elevation", "difficulty")
SCENARIO_FIELDS = ("scenario_id", "start_name", "start_node_id", "end_name", "end_node_id",
                   "category", "reference_gpx_file", "enabled", "notes")
METADATA_FIELDS = ("scenario_id", "source", "source_url", "acquisition_date", "routing_mode",
                   "reference_distance_km", "reference_time_min", "reference_elevation_gain_m",
                   "reference_elevation_loss_m", "reference_max_slope_percent",
                   "start_lat", "start_lon", "end_lat", "end_lon", "notes")
PARAMETERS = ("distance_km", "time_min", "elevation_gain_m", "elevation_loss_m", "max_slope_percent")
TOTALS = (*PARAMETERS, "average_slope_percent", "max_difficulty", "average_difficulty",
          "route_weight", "max_known_sac", "unknown_difficulty_distance_km", "unknown_difficulty_percent")
COUNTERS = ("visited_nodes", "analyzed_edges", "queue_pushes", "route_selection_time_ns",
            "execution_time_ms")
MODEL_FIELDS = ("unknown_sac_cost", "time_model_version", "steep_descent_degrees", "steep_descent_percent")
ROUTE_FIELDS = ("scenario_id", "category", "algorithm", "criterion", "status",
                *MODEL_FIELDS, *TOTALS, *COUNTERS, "json_file", "gpx_file", "diagnostic")


def read_table(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or set(fields) - set(reader.fieldnames):
            raise ValueError(f"{path}: niekompletny nagłówek CSV")
        records = []
        seen = set()
        for line, row in enumerate(reader, 2):
            if None in row or any(row[field] is None for field in fields):
                raise ValueError(f"{path}:{line}: nieprawidłowa liczba kolumn")
            record = {field: row[field].strip() for field in fields}
            key = record["scenario_id"]
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", key) or key in seen:
                raise ValueError(f"{path}:{line}: błędny lub powtórzony scenario_id {key!r}")
            seen.add(key)
            records.append(record)
        return records


def category(distance_km):
    return "short" if distance_km <= 5 else "medium" if distance_km <= 10 else "long"


def load_scenarios(path):
    scenarios = read_table(path, SCENARIO_FIELDS)
    for row in scenarios:
        enabled = row["enabled"].lower()
        if enabled not in {"true", "false", "1", "0"}:
            raise ValueError(f"{row['scenario_id']}: enabled musi mieć wartość true/false lub 1/0")
        row["enabled"] = enabled in {"true", "1"}
        if row["category"] not in {"short", "medium", "long", ""}:
            raise ValueError(f"{row['scenario_id']}: błędna kategoria")
        if not row["start_node_id"] or not row["end_node_id"]:
            raise ValueError(f"{row['scenario_id']}: wymagane ID obu węzłów")
    return scenarios


def load_metadata(path):
    result = {}
    for row in read_table(path, METADATA_FIELDS):
        for field in (*("reference_" + metric for metric in PARAMETERS),
                      "start_lat", "start_lon", "end_lat", "end_lon"):
            value = float(row[field]) if row[field] else None
            maximum = 90 if field.endswith("_lat") else 180
            valid = value is None or (
                math.isfinite(value) and
                (-maximum <= value <= maximum if field in {"start_lat", "start_lon", "end_lat", "end_lon"}
                 else value >= 0)
            )
            if not valid:
                raise ValueError(f"{row['scenario_id']}: błędna wartość {field}")
            row[field] = value
        result[row["scenario_id"]] = row
    return result


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def reference_path(root, filename):
    path = (root / filename).resolve()
    if not path.is_relative_to(root.resolve()) or path.suffix.lower() != ".gpx":
        raise ValueError("GPX musi znajdować się wewnątrz reference_gpx")
    return path
