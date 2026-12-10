"""Generate HikeUp routes without HTTP, authentication or database access."""
import argparse
import importlib.metadata
import math
import platform
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from study import (
    BUFFERS, COUNTERS, CRITERIA, ROOT, ROUTE_FIELDS, STUDY, TOTALS, category,
    load_metadata, load_scenarios, reference_path, sha256, write_csv, write_json,
)
from export_gpx import coordinate, export_gpx

from algorithms import astar, custom, dijkstra, greedy
from algorithms.common import SearchMetrics, make_directional_edge
from algorithms.weights import (
    STEEP_DESCENT_DEGREES, STEEP_DESCENT_PERCENT, TIME_MODEL_VERSION, UNKNOWN_SAC_COST,
    edge_weight,
)
from config import FULL_MAP_FILE, POI_FILE
from services.map_service import extract_edge_geometry
from services.routing_context import load_routing_context

MODEL_SETTINGS = {
    "unknown_sac_cost": UNKNOWN_SAC_COST,
    "time_model_version": TIME_MODEL_VERSION,
    "steep_descent_degrees": STEEP_DESCENT_DEGREES,
    "steep_descent_percent": STEEP_DESCENT_PERCENT,
}

ALGORITHMS = {
    "dijkstra": dijkstra.calculate_route, "astar": astar.calculate_route,
    "greedy": greedy.calculate_route, "custom": custom.calculate_route,
}


def node_coordinate(node):
    return coordinate(node["lat"], node["lng"], node.get("elevation"))


def edge_coordinates(edge, reverse):
    raw = edge.get("geometry") or edge.get("path") or edge.get("points") or edge.get("coordinates")
    positions = extract_edge_geometry(edge, reverse)
    if not positions:
        if raw:
            raise ValueError("Krawędź ma nieprawidłową geometrię")
        return []
    if len(positions) != len(raw):
        raise ValueError("Niekompletna geometria krawędzi")
    ordered = reversed(raw) if reverse else raw
    result = []
    for (lat, lon), item in zip(positions, ordered):
        height = (item.get("elevation", item.get("ele")) if isinstance(item, dict)
                  else item[2] if len(item) > 2 else None)
        result.append(coordinate(lat, lon, height))
    return result


def route_geometry(ctx, path, criterion, raw_cost):
    points = [node_coordinate(ctx.nodes_by_id[path[0]])]
    weights = []
    for source, target in zip(path, path[1:]):
        legal = [entry["edge"] for entry in ctx.graph[source] if entry["node"] == target]
        if len(legal) != 1:
            raise ValueError(f"Niejednoznaczny lub niedostępny łuk {source} → {target}")
        edge = ctx.edges_by_nodes[source, target]
        weights.append(edge_weight(make_directional_edge(edge, source, target), criterion))
        end = node_coordinate(ctx.nodes_by_id[target])
        segment = edge_coordinates(edge, edge["from"] != source)
        for item in (*segment, end):
            if points[-1][:2] != item[:2]:
                points.append(item)
            elif points[-1][2] is None and item[2] is not None:
                points[-1] = item
    if not math.isclose(math.fsum(weights), raw_cost, abs_tol=1e-10, rel_tol=1e-12):
        raise ValueError("Surowy koszt różni się od sumy wag legalnych łuków")
    return [points]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()


def selected_scenarios(study, selected):
    scenarios = load_scenarios(study / "scenarios.csv")
    enabled = [s for s in scenarios if s["enabled"] and (selected is None or s["scenario_id"] == selected)]
    if not enabled:
        raise ValueError("Brak pasujących aktywnych scenariuszy")
    return enabled


def run_provenance(output):
    now = datetime.now().astimezone()
    run = output / f"{now:%Y%m%dT%H%M%S}-{uuid4().hex[:8]}"
    status = git("status", "--porcelain")
    return run, {
        "run_id": run.name, "executed_at": now.isoformat(), "commit": git("rev-parse", "HEAD"),
        "git_dirty": bool(status), "git_status_porcelain": status.splitlines(),
        "python": platform.python_version(),
        "dependencies": dict(sorted((d.metadata["Name"], d.version)
                                    for d in importlib.metadata.distributions() if d.metadata["Name"])),
        "graph_sha256": {Path(path).name: sha256(Path(path)) for path in (FULL_MAP_FILE, POI_FILE)},
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path)
                          for folder in (ROOT / "research" / "scripts", ROOT / "backend" / "algorithms",
                                         ROOT / "backend" / "services", ROOT / "backend" / "models")
                          for path in sorted(folder.glob("*.py"))},
    }


def prepare_run(study, selected, criteria, tolerance):
    enabled = selected_scenarios(study, selected)
    metadata = load_metadata(study / "reference_metadata.csv")
    run, manifest = run_provenance(study / "results")
    manifest.update({
        "scenarios": enabled, "reference_metadata": metadata, "references": {},
        "configuration_sha256": {name: sha256(study / name)
                                 for name in ("scenarios.csv", "reference_metadata.csv")},
        "settings": {**MODEL_SETTINGS, "criteria": criteria, "algorithms": list(ALGORITHMS),
                     "custom": {"personalization_enabled": False, "prefer_shelters": False,
                                "baseline_route_supplied": False},
                     "variant": "A", "epsg": 2180, "buffers_m": BUFFERS,
                     "endpoint_tolerance_m": tolerance},
        "execution_order": [[s["scenario_id"], k, a] for s in enabled for k in criteria for a in ALGORITHMS],
    })
    (run / "inputs" / "reference_gpx").mkdir(parents=True, exist_ok=False)
    for folder in ("generated_routes", "plots", "maps"):
        (run / folder).mkdir()
    for filename in manifest["configuration_sha256"]:
        shutil.copyfile(study / filename, run / "inputs" / filename)
    for item in enabled:
        key = item["scenario_id"]
        row = metadata.get(key, {})
        distance = row.get("reference_distance_km")
        item["effective_category"] = category(distance) if distance is not None else item["category"]
        item["category_source"] = "reference_metadata" if distance is not None else "provisional"
        ref = manifest["references"][key] = {"filename": item["reference_gpx_file"], "status": "missing"}
        if not ref["filename"]:
            continue
        try:
            original = reference_path(study / "reference_gpx", ref["filename"])
            if original.is_file():
                archived = run / "inputs" / "reference_gpx" / f"{key}.gpx"
                shutil.copyfile(original, archived)
                ref.update(status="archived", file=archived.relative_to(run).as_posix(), sha256=sha256(archived))
        except (OSError, ValueError) as error:
            ref.update(status="invalid", error=str(error))
    write_json(run / "manifest.json", manifest)
    return run, manifest


def search_route(ctx, scenario, algorithm, criterion, options):
    start, end = scenario["start_node_id"], scenario["end_node_id"]
    metrics = SearchMetrics()
    result = None
    status, diagnostic = "ok", ""
    try:
        if start not in ctx.nodes_by_id or end not in ctx.nodes_by_id:
            status, diagnostic = "unknown_node", "ID spoza zbioru węzłów"
        else:
            result = ALGORITHMS[algorithm](ctx.nodes, ctx.edges, start, end, criterion,
                                           routing_context=ctx, points=ctx.points, metrics=metrics, **options)
            if result is None:
                status, diagnostic = "no_route", "Brak połączenia w legalnym grafie"
    except Exception as error:
        status, diagnostic = "error", f"{type(error).__name__}: {error}"
    return result, result["metrics"] if result is not None else metrics.as_dict(), status, diagnostic


def generate(ctx, scenario, algorithm, criterion, run, *, variant=None, options=None, model_settings=None):
    key = scenario["scenario_id"]
    start, end = scenario["start_node_id"], scenario["end_node_id"]
    artifact = run / "generated_routes" / f"{key}__{variant or algorithm}__{criterion}"
    row = {**(model_settings or MODEL_SETTINGS), "scenario_id": key,
           "category": scenario["effective_category"], "algorithm": algorithm, "criterion": criterion}
    if options is None:
        options = {"personalization_enabled": False} if algorithm == "custom" else {}
    result, stats, status, diagnostic = search_route(ctx, scenario, algorithm, criterion, options)
    row.update(status=status, diagnostic=diagnostic)
    geometry = None
    endpoints = None
    try:
        if status != "unknown_node":
            endpoints = [node_coordinate(ctx.nodes_by_id[node]) for node in (start, end)]
        if result is not None:
            row.update({field: result["raw_totals"].get(field) for field in TOTALS})
            geometry = route_geometry(ctx, result["path"], criterion, row["route_weight"])
            gpx = artifact.with_suffix(".gpx")
            export_gpx(gpx, geometry, artifact.name)
            row["gpx_file"] = gpx.relative_to(run).as_posix()
    except Exception as error:
        row.update(status="geometry_error", diagnostic=f"{type(error).__name__}: {error}")
    row.update({field: stats.get(field) for field in COUNTERS})
    json_file = artifact.with_suffix(".json")
    row["json_file"] = json_file.relative_to(run).as_posix()
    write_json(json_file, {
        **row, "start_node_id": start, "end_node_id": end, "endpoints_wgs84": endpoints,
        "path": result["path"] if result else None, "geometry_wgs84": geometry,
        "raw_totals": result["raw_totals"] if result else None, "metrics": stats,
        "warnings": result["warnings"] if result else [],
        "profile_evaluation": result["profile_evaluation"] if result else {},
    })
    return row


def run_study(study, scenario=None, criteria=("distance", "time"), tolerance=50):
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Tolerancja musi być skończona i nieujemna")
    if not criteria or len(set(criteria)) != len(criteria) or set(criteria) - set(CRITERIA):
        raise ValueError("Kryteria muszą być poprawne i niepowtarzalne")
    run, manifest = prepare_run(study, scenario, criteria, tolerance)
    context = load_routing_context()
    scenarios = {s["scenario_id"]: s for s in manifest["scenarios"]}
    rows = [generate(context, scenarios[key], algorithm, criterion, run)
            for key, criterion, algorithm in manifest["execution_order"]]
    write_csv(run / "routes.csv", ROUTE_FIELDS, rows)
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study-dir", type=Path, default=STUDY)
    parser.add_argument("--scenario", help="ID jednego aktywnego scenariusza")
    parser.add_argument("--criteria", choices=CRITERIA, nargs="+", default=["distance", "time"])
    parser.add_argument("--endpoint-tolerance-m", type=float, default=50)
    args = parser.parse_args()
    try:
        print(run_study(args.study_dir, args.scenario, args.criteria, args.endpoint_tolerance_m).resolve())
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
