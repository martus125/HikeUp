"""Create tables, summaries and publication-resolution PNG plots."""
import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from study import write_csv

LABELS = {
    "distance_km": "Dystans [km]",
    "time_min": "Czas przejścia [min]",
    "elevation_gain_m": "Suma podejść [m]",
    "elevation_loss_m": "Suma zejść [m]",
    "max_slope_percent": "Maksymalne nachylenie [p.p.]",
}
SUMMARY_FIELDS = ("group", "value", "metric", "radius_m", "n", "mean", "median", "min", "max")


def read_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def summarize(differences, spatial):
    groups = defaultdict(list)
    for rows, fields, accepted in (
        (differences, ("signed_difference", "absolute_difference", "percent_difference",
                       "absolute_percent_difference"), {"ok"}),
        (spatial, ("agreement_percent", "reverse_agreement_percent"), {"ok"}),
    ):
        for row in rows:
            for group in ("algorithm", "criterion", "category"):
                for field in fields:
                    metric = f"{row['parameter']}.{field}" if "parameter" in row else field
                    values = groups[group, row[group], metric, row.get("radius_m", "")]
                    if row["status"] in accepted and row["endpoint_status"] == "ok" and row[field] != "":
                        values.append(float(row[field]))
    return [
        {"group": group, "value": value, "metric": metric, "radius_m": radius, "n": len(values),
         **({"mean": statistics.mean(values), "median": statistics.median(values),
             "min": min(values), "max": max(values)} if values else {})}
        for (group, value, metric, radius), values in sorted(groups.items())
    ]


def plot(output, rows, value_field, ylabel, baseline=None):
    groups = defaultdict(list)
    for row in rows:
        if row["status"] == "ok" and row["endpoint_status"] == "ok" and row[value_field] != "":
            groups[(row["algorithm"], row["criterion"])].append(float(row[value_field]))
    if not groups:
        return False
    labels = sorted(groups)
    width = max(8, len(labels) * 1.05)
    fig, ax = plt.subplots(figsize=(width, 5), layout="constrained")
    try:
        for index, key in enumerate(labels, 1):
            values = groups[key]
            if len(values) >= 5:
                ax.boxplot(values, positions=[index], widths=0.45, manage_ticks=False)
            else:
                ax.scatter([index] * len(values), values, color="#156783", zorder=3)
        if baseline is not None:
            ax.axhline(baseline, color="#777777", linewidth=0.8, linestyle="--")
        ax.set_xticks(range(1, len(labels) + 1), [f"{a}\n{k}" for a, k in labels])
        ax.set_xlabel("Algorytm i kryterium")
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", alpha=0.25)
        with output.open("xb") as stream:
            fig.savefig(stream, format="png", dpi=300)
    finally:
        plt.close(fig)
    return True


def generate_reports(run):
    parameters = read_table(run / "parameter_differences.csv")
    spatial = read_table(run / "spatial_agreement.csv")
    write_csv(run / "summary.csv", SUMMARY_FIELDS, summarize(parameters, spatial))
    count = 0
    for field, label in LABELS.items():
        count += plot(run / "plots" / f"delta_{field}.png",
                      [r for r in parameters if r["parameter"] == field],
                      "signed_difference", "HikeUp − referencja · " + label, baseline=0)
    for radius in (25, 50, 100):
        rows = [r for r in spatial if r["radius_m"] == str(radius)]
        for field, label in (("agreement_percent", "Zgodność HikeUp względem referencji"),
                             ("reverse_agreement_percent", "Zgodność referencji względem HikeUp")):
            count += plot(run / "plots" / f"{field}_{radius}m.png", rows, field, f"{label} · {radius} m [%]")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    print(f"Zapisane wykresy: {generate_reports(args.run)}")


if __name__ == "__main__":
    main()
