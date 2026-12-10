"""Run the personalization and performance studies on the local routing graph."""
import argparse
import hashlib
import json
import platform
import shutil
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter_ns

from study import (
    COUNTERS, MODEL_FIELDS, ROOT, ROUTE_FIELDS, STUDY, TOTALS, read_json, sha256,
    write_csv, write_json,
)
from run_route_comparison import (
    MODEL_SETTINGS, generate, run_provenance, search_route, selected_scenarios,
)

from algorithms import custom, weights
from algorithms.access import difficulty_is_known
from models.experience_config import (
    EXPERIENCE_LIMITS, apply_shelter_preference, get_limits, validate_custom_limits,
)
from services.routing_context import load_routing_context

CRITERIA = ("distance", "time")
SAC_POLICIES = (2, 4, 6)
METHODS = ("dijkstra", "astar", "greedy", "custom_off", "custom_profile")
PHASES = (("warmup", 3), ("measured", 20))
CUSTOM_COUNTERS = ("internal_searches", "internal_searches_succeeded", "internal_searches_failed",
                   "candidates_generated", "candidates_unique", "shelter_attempts", "baseline_reused")
TIMING_GROUP = ("scenario_id", "category", "criterion", "algorithm", "profile")
TIMING_FIELDS = (*TIMING_GROUP, *MODEL_FIELDS, "phase", "repetition", "position",
                 "status", "diagnostic", "path_sha256", *TOTALS, *COUNTERS, *CUSTOM_COUNTERS,
                 "dijkstra_cost", "cost_difference", "cost_difference_percent")
SUMMARY_FIELDS = (*TIMING_GROUP, "status", "n", "timed_n", "median_ns", "mean_ns", "min_ns",
                  "max_ns", "q1_ns", "q3_ns", "iqr_ns")
PERSONAL_FIELDS = (
    *ROUTE_FIELDS, "comparison", "variant", "profile", "personalized", "prefer_shelters",
    "baseline_distance_km", "recommendation_status", "selection_reason", "fallback_used",
    "assessment_complete", "sac_limit_status", "violation_count", "unverified_count",
    "constraint_checks", "steep_distance_m", "max_consecutive_steep_m",
    "known_difficulty_excess_distance_km", "visited_shelters", "shelters_visited_count",
    "path_changed_vs_off", "extra_distance_vs_off_km", "extra_time_vs_off_min",
    "path_changed_vs_no_shelter", "extra_distance_vs_no_shelter_km", "extra_time_vs_no_shelter_min",
)


def prepare_experiment(kind, study, output, scenario, settings):
    source = study / "scenarios.csv"
    scenarios = selected_scenarios(study, scenario)
    for item in scenarios:
        item["effective_category"] = item["category"]
        item["category_source"] = "scenarios.csv"
    run, manifest = run_provenance(output)
    (run / "inputs").mkdir(parents=True, exist_ok=False)
    snapshot = run / "inputs" / source.name
    shutil.copyfile(source, snapshot)
    manifest.update(study=kind, scenarios=scenarios, platform=platform.platform(),
                    processor=platform.processor(), configuration_sha256={source.name: sha256(snapshot)},
                    settings={**MODEL_SETTINGS, "criteria": CRITERIA,
                              "baseline_route_supplied": False, **settings})
    return run, manifest


def evaluate_path(ctx, artifact, limits, shortest_distance, shelters):
    path, totals = artifact["path"], artifact["raw_totals"]
    if path is None:
        return {}
    detour = totals["distance_km"] / shortest_distance if shortest_distance else None
    evaluation = custom.evaluate_route_profile(path, totals, ctx.edges_by_nodes, limits, detour)
    checks = dict(evaluation["constraint_checks"])
    preferences = [("max_slope_percent", checks["absolute_max_slope_percent"]["actual"],
                    "%", "max_slope_exceeded")]
    if detour is not None:
        preferences.append(("max_detour_ratio", detour, "×", "detour_ratio_exceeded"))
    for key, actual, unit, code in preferences:
        limit = evaluation["limits"][key]
        exceeded = code in evaluation["violations"]
        checks[key] = {"limit": limit, "actual": actual, "unit": unit, "code": code,
                       "met": not exceeded, "excess": max(0, actual - limit) if exceeded else 0,
                       "individual": False}
    # Keep numeric excesses in their native units. Unknown SAC is counted separately.
    visited = custom.visited_shelters(path, shelters)
    reported = artifact["profile_evaluation"]
    reason = reported.get("selection_reason")
    return {
        "recommendation_status": reported.get("recommendation_status"),
        "selection_reason": reason,
        "fallback_used": reason in ("easiest_reasonable_route_to_requested_goal",
                                    "difficult_route_with_shelter_within_extra_limit"),
        "assessment_complete": evaluation["assessment_complete"],
        "sac_limit_status": checks["max_difficulty"]["status"],
        "violation_count": len(evaluation["violations"]),
        "unverified_count": sum(check["met"] is None for check in checks.values()),
        "constraint_checks": json.dumps(checks, ensure_ascii=False),
        "steep_distance_m": evaluation["route"]["steep_distance_m"],
        "max_consecutive_steep_m": evaluation["route"]["max_consecutive_steep_m"],
        "known_difficulty_excess_distance_km": sum(
            edge["distance_km"] for pair in zip(path, path[1:])
            if difficulty_is_known(edge := ctx.edges_by_nodes[pair])
            and edge["difficulty"] > limits["max_difficulty"]
        ),
        "visited_shelters": json.dumps(visited, ensure_ascii=False),
        "shelters_visited_count": len({item["routing_node_id"] for item in visited}),
    }


def route_delta(artifact, reference, suffix):
    if artifact["path"] is None or reference["path"] is None:
        return {}
    raw, baseline = artifact["raw_totals"], reference["raw_totals"]
    return {
        f"path_changed_vs_{suffix}": artifact["path"] != reference["path"],
        f"extra_distance_vs_{suffix}_km": raw["distance_km"] - baseline["distance_km"],
        f"extra_time_vs_{suffix}_min": raw["time_min"] - baseline["time_min"],
    }


def personalization_rows(ctx, scenario, run, profiles, shelters):
    shortest, _, _, _ = search_route(ctx, scenario, "dijkstra", "distance", {})
    shortest_distance = shortest["raw_totals"]["distance_km"] if shortest else None
    original_q = weights.UNKNOWN_SAC_COST
    try:
        for q in SAC_POLICIES:
            weights.UNKNOWN_SAC_COST = q
            model = {**MODEL_SETTINGS, "unknown_sac_cost": q}
            for criterion in CRITERIA:
                off_row = generate(ctx, scenario, "custom", criterion, run,
                                   variant=f"q{q}__off", model_settings=model)
                off = read_json(run / off_row["json_file"])
                for profile, limits in profiles.items():
                    off_assessment = evaluate_path(ctx, off, limits, shortest_distance, shelters)
                    no_shelter = None
                    for prefer in (False, True):
                        comparison = f"q{q}__{profile}__shelter_{int(prefer)}"
                        on_row = generate(
                            ctx, scenario, "custom", criterion, run, variant=comparison,
                            options={"user_limits": apply_shelter_preference(limits, prefer)},
                            model_settings=model,
                        )
                        on = read_json(run / on_row["json_file"])
                        if not prefer:
                            no_shelter = on
                        group = {"comparison": comparison, "profile": profile,
                                 "prefer_shelters": prefer, "baseline_distance_km": shortest_distance}
                        yield {**off_row, **group, "variant": "off", "personalized": False,
                               **off_assessment}
                        yield {**on_row, **group, "variant": "on", "personalized": True,
                               **evaluate_path(ctx, on, limits, shortest_distance, shelters),
                               **route_delta(on, off, "off"),
                               **route_delta(on, no_shelter, "no_shelter")}
    finally:
        weights.UNKNOWN_SAC_COST = original_q


def run_personalization(study, output, scenario, individual_profile, overrides):
    validate_custom_limits(overrides)
    if not overrides:
        raise ValueError("Badanie personalizacji wymaga co najmniej jednego własnego limitu.")
    profiles = {profile: get_limits(profile) for profile in EXPERIENCE_LIMITS}
    profiles["individual"] = get_limits(individual_profile, overrides)
    run, manifest = prepare_experiment("personalization", study, output, scenario, {
        "unknown_sac_policies": SAC_POLICIES, "profiles": profiles,
        "shelter_preference": (False, True),
    })
    # Every route row identifies its own q. There is no single q for this run.
    del manifest["settings"]["unknown_sac_cost"]
    (run / "generated_routes").mkdir()
    ctx = load_routing_context()
    shelters = custom.map_shelters(ctx.nodes, ctx.points, ctx.node_ids)
    write_json(run / "manifest.json", manifest)
    write_csv(run / "personalization.csv", PERSONAL_FIELDS, (
        row for item in manifest["scenarios"]
        for row in personalization_rows(ctx, item, run, profiles, shelters)
    ))
    return run


def balanced_order(repetition):
    # Williams design for five methods. Reverse the second block for odd n.
    size = len(METHODS)
    shift = repetition % size
    order = tuple(METHODS[(index + shift) % size] for index in (0, 1, 4, 2, 3))
    return order if (repetition // size) % 2 == 0 else order[::-1]


def timing_round(ctx, scenario, criterion, profile, limits, phase, repetition):
    rows = []
    for position, method in enumerate(balanced_order(repetition), 1):
        algorithm, options = method, {}
        if method in ("custom_off", "custom_profile"):
            algorithm = "custom"
            options = {"personalization_enabled": method == "custom_profile"}
            if method == "custom_profile":
                options["user_limits"] = limits
        result, metrics, status, diagnostic = search_route(ctx, scenario, algorithm, criterion, options)
        row = {**MODEL_SETTINGS, "scenario_id": scenario["scenario_id"],
               "category": scenario["effective_category"], "criterion": criterion,
               "algorithm": method, "profile": profile if method == "custom_profile" else "",
               "phase": phase, "repetition": repetition + 1, "position": position,
               "status": status, "diagnostic": diagnostic,
               **{key: metrics.get(key) for key in (*COUNTERS, *CUSTOM_COUNTERS)}}
        if status != "ok" and not row["route_selection_time_ns"]:
            row["route_selection_time_ns"] = None
        if result is not None:
            row.update({key: result["raw_totals"].get(key) for key in TOTALS})
            row["path_sha256"] = hashlib.sha256(json.dumps(result["path"]).encode()).hexdigest()
        rows.append(row)
    baseline = next(row for row in rows if row["algorithm"] == "dijkstra").get("route_weight")
    for row in rows:
        cost = row.get("route_weight")
        if baseline is not None and cost is not None:
            delta = cost - baseline
            row.update(dijkstra_cost=baseline, cost_difference=delta,
                       cost_difference_percent=100 * delta / baseline if baseline > 0 else None)
    return rows


def timing_summary(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["phase"] == "measured":
            groups[tuple(row[field] for field in TIMING_GROUP) + (row["status"],)].append(
                row["route_selection_time_ns"])
    for group, values in groups.items():
        times = [value for value in values if value is not None]
        summary = dict(zip((*TIMING_GROUP, "status"), group), n=len(values), timed_n=len(times))
        if times:
            q1, _, q3 = quantiles(times, n=4, method="inclusive") if len(times) > 1 else times * 3
            summary.update(median_ns=median(times), mean_ns=mean(times), min_ns=min(times),
                           max_ns=max(times), q1_ns=q1, q3_ns=q3, iqr_ns=q3 - q1)
        yield summary


def run_performance(study, output, scenario, profile):
    limits = get_limits(profile)
    run, manifest = prepare_experiment("performance", study, output, scenario, {
        "profile": limits, "methods": METHODS, "repetitions": dict(PHASES),
        "order_by_phase": {phase: [balanced_order(i) for i in range(count)]
                           for phase, count in PHASES},
        "time_metric": "route_selection_time_ns", "quartiles": "inclusive",
    })
    started = perf_counter_ns()
    ctx = load_routing_context()
    manifest["context_preparation_time_ns"] = perf_counter_ns() - started
    write_json(run / "manifest.json", manifest)
    rows = [row for item in manifest["scenarios"] for criterion in CRITERIA
            for phase, count in PHASES for repetition in range(count)
            for row in timing_round(ctx, item, criterion, profile, limits, phase, repetition)]
    write_csv(run / "timings.csv", TIMING_FIELDS, rows)
    write_csv(run / "summary.csv", SUMMARY_FIELDS, timing_summary(rows))
    return run


def parse_limits(entries):
    limits = {}
    for entry in entries:
        key, separator, value = entry.partition("=")
        if not separator or key in limits:
            raise ValueError(f"Oczekiwano unikatowego limitu POLE=LICZBA: {entry!r}")
        limits[key] = json.loads(value)
    return limits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="experiment", required=True)
    for name in ("personalization", "performance"):
        command = subcommands.add_parser(name)
        command.add_argument("--study-dir", type=Path, default=STUDY, help="Katalog z scenarios.csv")
        command.add_argument("--output-dir", type=Path, default=None, help="Katalog nadrzędny przebiegów")
        command.add_argument("--scenario", help="ID jednego aktywnego scenariusza")
        command.add_argument("--profile", choices=tuple(EXPERIENCE_LIMITS), default="intermediate")
        if name == "personalization":
            command.add_argument("--limit", action="append", required=True, metavar="POLE=LICZBA",
                                 help="Własny limit nakładany na --profile. Opcję można powtarzać.")
    args = parser.parse_args()
    folder = "02_personalization" if args.experiment == "personalization" else "03_performance"
    output = args.output_dir or ROOT / "research" / folder / "results"
    try:
        if args.experiment == "personalization":
            run = run_personalization(args.study_dir, output, args.scenario, args.profile,
                                      parse_limits(args.limit))
        else:
            run = run_performance(args.study_dir, output, args.scenario, args.profile)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    print(run.resolve())


if __name__ == "__main__":
    main()
