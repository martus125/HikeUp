"""Compare archived reference GPX and HikeUp routes using metric corridors."""
import argparse
import csv
import math
from pathlib import Path

from pyproj import Geod, Transformer
from shapely import LineString, MultiLineString, prepare

from export_gpx import read_gpx
from study import PARAMETERS, read_json, sha256, write_csv, write_json

PROJECTION = Transformer.from_crs(4326, 2180, always_xy=True)
GEOD = Geod(ellps="WGS84")
KEYS = ("scenario_id", "category", "algorithm", "criterion")
SPATIAL_FIELDS = (*KEYS, "radius_m", "status", "endpoint_status", "start_offset_m", "end_offset_m",
                  "hikeup_length_m", "reference_length_m", "inside_m", "outside_m",
                  "agreement_percent", "reverse_agreement_percent", "diagnostic")
DIFFERENCE_FIELDS = (*KEYS, "parameter", "status", "endpoint_status", "hikeup", "reference",
                     "reference_origin", "reference_value_kind", "signed_difference", "absolute_difference",
                     "percent_difference", "absolute_percent_difference")


def project_segments(segments):
    projected = []
    for segment in segments:
        if not segment:
            continue
        x, y = PROJECTION.transform([p[1] for p in segment], [p[0] for p in segment], errcheck=True)
        coordinates = list(zip(x, y))
        if not all(math.isfinite(value) for pair in coordinates for value in pair):
            raise ValueError("Niepoprawna geometria po transformacji")
        if len(coordinates) >= 2:
            line = LineString(coordinates)
            if line.length:
                projected.append(line)
    return projected


def elementary_edges(lines):
    for line in lines:
        points = list(line.coords)
        for left, right in zip(points, points[1:]):
            if left != right:
                yield LineString((left, right))


def corridor(lines, radius):
    polygon = MultiLineString(lines).buffer(radius, quad_segs=32)
    prepare(polygon)
    return polygon


def geometry_metrics(hike, reference, radius):
    hike_length = math.fsum(line.length for line in hike)
    reference_length = math.fsum(line.length for line in reference)
    metrics = {"hikeup_length_m": hike_length, "reference_length_m": reference_length}
    if not hike_length or not reference_length:
        return {**metrics, "status": "zero_length"}
    ref_buffer, hike_buffer = corridor(reference, radius), corridor(hike, radius)

    def inside(lines, buffer):
        return math.fsum(edge.intersection(buffer).length
                         for edge in elementary_edges(lines) if buffer.intersects(edge))

    match = min(hike_length, inside(hike, ref_buffer))
    reverse_match = min(reference_length, inside(reference, hike_buffer))
    return {
        **metrics, "status": "ok", "inside_m": match, "outside_m": hike_length - match,
        "agreement_percent": 100 * match / hike_length,
        "reverse_agreement_percent": 100 * reverse_match / reference_length,
    }


def endpoint_comparison(reference, endpoints, tolerance):
    if not endpoints:
        return {"endpoint_status": "unavailable"}
    offsets = []
    for expected, actual in zip(endpoints, (reference[0][0], reference[-1][-1])):
        offsets.append(GEOD.inv(expected[1], expected[0], actual[1], actual[0])[2])
    return {"start_offset_m": offsets[0], "end_offset_m": offsets[1],
            "endpoint_status": "review" if max(offsets) > tolerance else "ok"}


def differences(hikeup, reference):
    if hikeup is None or reference is None:
        return {}
    delta = hikeup - reference
    percent = 100 * delta / reference if reference != 0 else None
    return {"signed_difference": delta, "absolute_difference": abs(delta),
            "percent_difference": percent,
            "absolute_percent_difference": abs(percent) if percent is not None else None}


def load_reference(run, record):
    if record["status"] != "archived":
        return None, record["status"], record.get("error", "")
    try:
        path = run / record["file"]
        if sha256(path) != record["sha256"]:
            raise ValueError("Suma kontrolna kopii GPX jest niezgodna")
        return read_gpx(path), "ok", ""
    except (ValueError, OSError) as error:
        return None, "invalid", str(error)


def read_routes(run):
    with (run / "routes.csv").open(encoding="utf-8-sig", newline="") as stream:
        return [read_json(run / row["json_file"]) for row in csv.DictReader(stream)]


def compare_run(run, comparable_slope=()):
    manifest = read_json(run / "manifest.json")
    if set(comparable_slope) - manifest["references"].keys():
        raise ValueError("Podano nieznane ID dla porównywalnego nachylenia")
    if any((run / name).exists() for name in ("spatial_agreement.csv", "parameter_differences.csv",
                                              "comparison_settings.json")):
        raise FileExistsError("Porównanie już zapisano. Użyj nowego przebiegu.")
    tolerance = manifest["settings"]["endpoint_tolerance_m"]
    references = {}
    for key, record in manifest["references"].items():
        segments, status, diagnostic = load_reference(run, record)
        try:
            lines = project_segments(segments) if segments else []
        except (ValueError, RuntimeError) as error:
            status, diagnostic, lines = "invalid", str(error), []
        references[key] = (segments, status, diagnostic, lines)
    spatial, parameters = [], []
    for route in read_routes(run):
        key = route["scenario_id"]
        identifiers = {field: route[field] for field in KEYS}
        ref, ref_status, diagnostic, ref_lines = references[key]
        endpoints = (endpoint_comparison(ref, route["endpoints_wgs84"], tolerance)
                     if ref_status == "ok" else {"endpoint_status": "unavailable"})
        hike_status = route["status"]
        hike_diagnostic = route.get("diagnostic", "")
        try:
            hike_lines = project_segments(route["geometry_wgs84"]) if hike_status == "ok" else []
        except (ValueError, RuntimeError, TypeError) as error:
            hike_status, hike_diagnostic, hike_lines = "geometry_error", str(error), []
        for radius in manifest["settings"]["buffers_m"]:
            if hike_status != "ok":
                stats = {"status": hike_status, "diagnostic": hike_diagnostic}
            elif ref_status != "ok":
                stats = {"status": f"reference_{ref_status}", "diagnostic": diagnostic}
            else:
                stats = geometry_metrics(hike_lines, ref_lines, radius)
            spatial.append({**identifiers, "radius_m": radius, **endpoints, **stats})
        metadata = manifest["reference_metadata"].get(key, {})
        for field in PARAMETERS:
            hike_value = (route["raw_totals"] or {}).get(field)
            ref_value = metadata.get("reference_" + field)
            status = "ok" if hike_value is not None and ref_value is not None else "missing"
            if status == "ok" and field == "max_slope_percent" and key not in comparable_slope:
                status = "method_unverified"
            if status == "ok" and endpoints["endpoint_status"] != "ok":
                status = ("endpoint_review" if endpoints["endpoint_status"] == "review"
                          else "endpoint_unverified")
            has_comparable_values = status in {"ok", "endpoint_review", "endpoint_unverified"}
            parameters.append({
                **identifiers, "parameter": field, "status": status, **endpoints,
                "hikeup": hike_value, "reference": ref_value,
                "reference_origin": metadata.get("source", "") if ref_value is not None else "",
                "reference_value_kind": "manual_metadata" if ref_value is not None else "",
                **(differences(hike_value, ref_value) if has_comparable_values else {}),
            })
    write_csv(run / "spatial_agreement.csv", SPATIAL_FIELDS, spatial)
    write_csv(run / "parameter_differences.csv", DIFFERENCE_FIELDS, parameters)
    write_json(run / "comparison_settings.json", {"comparable_slope": list(comparable_slope),
                                                  "source_of_parameter_values": "manual_metadata"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--comparable-slope", action="append", default=[], metavar="SCENARIO_ID",
                        help="Potwierdź zgodną metodę nachylenia dla wskazanego przypadku")
    args = parser.parse_args()
    try:
        compare_run(args.run, args.comparable_slope)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
