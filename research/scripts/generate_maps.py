"""Render offline PNG maps of HikeUp, a reference GPX and the 50 m corridor."""
import argparse
import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as PlotPath
from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar
from shapely.geometry.polygon import orient

from compare_geometry import corridor, elementary_edges, load_reference, project_segments, read_routes
from study import read_json

COLORS = {"reference": "#7552a3", "hikeup": "#156783", "outside": "#b72c31", "corridor": "#d6c9e6"}


def draw_lines(ax, geometry, color, width, zorder):
    if geometry.geom_type == "LineString" and not geometry.is_empty:
        ax.plot(*geometry.xy, color=color, linewidth=width, zorder=zorder)
    elif hasattr(geometry, "geoms"):
        for item in geometry.geoms:
            draw_lines(ax, item, color, width, zorder)


def draw_buffer(ax, geometry):
    polygons = [geometry] if geometry.geom_type == "Polygon" else geometry.geoms
    for polygon in polygons:
        polygon = orient(polygon)
        paths = [PlotPath(list(ring.coords), closed=True)
                 for ring in (polygon.exterior, *polygon.interiors)]
        ax.add_patch(PathPatch(PlotPath.make_compound_path(*paths), facecolor=COLORS["corridor"],
                               edgecolor="none", alpha=0.65))


def render_map(output, hike, reference, title, agreement, review=False, endpoints=None):
    buffer = corridor(reference, 50)
    fig, ax = plt.subplots(figsize=(8, 6), layout="constrained")
    try:
        draw_buffer(ax, buffer)
        for line in reference:
            draw_lines(ax, line, COLORS["reference"], 2, 2)
        for line in hike:
            draw_lines(ax, line, COLORS["hikeup"], 1.5, 3)
        for edge in elementary_edges(hike):
            draw_lines(ax, edge.difference(buffer), COLORS["outside"], 2.2, 4)
        endpoints = endpoints or (hike[0].coords[0], hike[-1].coords[-1])
        for xy, label, offset in zip(endpoints, ("Start", "Cel"), ((6, 8), (6, -12))):
            ax.scatter(*xy, color="#242627", s=18, zorder=5)
            ax.annotate(label, xy, xytext=offset, textcoords="offset points", zorder=6)
        ax.autoscale_view()
        width = ax.get_xlim()[1] - ax.get_xlim()[0]
        scale = 10 ** math.floor(math.log10(width / 4))
        ax.add_artist(AnchoredSizeBar(ax.transData, scale, f"{scale:g} m", "lower right",
                                     frameon=True, size_vertical=width * 0.003))
        handles = [
            Line2D([], [], color=COLORS["reference"], label="Trasa referencyjna"),
            Line2D([], [], color=COLORS["hikeup"], label="Trasa HikeUp"),
            Line2D([], [], color=COLORS["outside"], label="HikeUp poza korytarzem"),
            Patch(facecolor=COLORS["corridor"], label="Korytarz 50 m"),
        ]
        ax.legend(handles=handles, loc="best")
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_xlabel("Współrzędna wschodnia EPSG:2180 [m]")
        ax.set_ylabel("Współrzędna północna EPSG:2180 [m]")
        ax.ticklabel_format(useOffset=False)
        detail = " • punkty końcowe do weryfikacji" if review else ""
        ax.set_title(f"{title}\nZgodność w korytarzu 50 m: {agreement:.1f}%{detail}")
        with output.open("xb") as stream:
            fig.savefig(stream, format="png", dpi=300)
    finally:
        plt.close(fig)


def generate_maps(run):
    manifest = read_json(run / "manifest.json")
    with (run / "spatial_agreement.csv").open(encoding="utf-8-sig", newline="") as stream:
        matches = {(r["scenario_id"], r["algorithm"], r["criterion"]): r
                   for r in csv.DictReader(stream) if r["radius_m"] == "50" and r["status"] == "ok"}
    references = {}
    count = 0
    for route in read_routes(run):
        key = route["scenario_id"], route["algorithm"], route["criterion"]
        row = matches.get(key)
        if row is None:
            continue
        if key[0] not in references:
            segments, status, diagnostic = load_reference(run, manifest["references"][key[0]])
            if status != "ok":
                raise ValueError(f"{key[0]}: {diagnostic}")
            references[key[0]] = project_segments(segments)
        render_map(run / "maps" / ("__".join(key) + ".png"), project_segments(route["geometry_wgs84"]),
                   references[key[0]], " · ".join(key), float(row["agreement_percent"]),
                   row["endpoint_status"] == "review")
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    print(f"Zapisane mapy: {generate_maps(args.run)}")


if __name__ == "__main__":
    main()
