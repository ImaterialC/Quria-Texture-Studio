"""Selection and adoption checks on flattened Name PNG measurements."""

from __future__ import annotations

from collections import defaultdict
from statistics import mean, median


def groups(rows: list[dict], key: str) -> dict[str, list]:
    buckets = defaultdict(list)
    for row in rows:
        buckets[row[key]].append(row)
    return dict(sorted(buckets.items()))


def summary(rows: list[dict]) -> dict:
    """Plain pair means and medians. An invalid pair invalidates the group."""
    result = {"count": len(rows), "valid": bool(rows) and all(not r["error"] for r in rows)}
    if result["valid"]:
        result.update({k: mean(r[k] for r in rows) for k in ("iou", "mae", "loss")})
        result.update({k: median(r[k] for r in rows) for k in ("width", "name_top", "va_top")})
    return result


def breakdown(rows: list[dict]) -> dict:
    return {key: {label: summary(group) for label, group in groups(rows, key).items()}
            for key in ("character", "palette", "dimensions")}


def select(training: list[dict]) -> str | None:
    """Consumes only the caller's training slice. No score from another slice is read."""
    expected = {r["id"] for r in training}
    ranked = []
    for key, rows in groups(training, "profile").items():
        if ({r["id"] for r in rows} != expected or len(rows) != len(expected)
                or any(r["error"] for r in rows)):
            continue
        losses = [mean(r["loss"] for r in group) for group in groups(rows, "character").values()]
        ranked.append((mean(losses), max(losses), key))
    return min(ranked)[2] if ranked else None


def selections(candidates: list[dict]) -> dict:
    characters = groups(candidates, "character")
    folds = {name: select([r for r in candidates if r["character"] != name]) for name in characters}
    return {"folds": folds, "winner": select(candidates)}


def validate_folds(locked: dict, candidates: list[dict], controls: list[dict]) -> dict:
    folds = {}
    for name, key in locked["folds"].items():
        test = [r for r in candidates if r["profile"] == key and r["character"] == name]
        control = [r for r in controls if r["character"] == name]
        folds[name] = {"profile": key, "control": summary(control), "held_out": summary(test)}
    valid = len(folds) == 4 and all(
        f["held_out"]["valid"] and f["control"]["valid"]
        and f["held_out"]["count"] == f["control"]["count"] for f in folds.values()
    )
    result = {"folds": folds, "valid": valid}
    if valid:
        for side in ("control", "held_out"):
            result[side] = mean(f[side]["loss"] for f in folds.values())
    return result


def clean_failures(controls: list[dict], winners: list[dict], cv: dict) -> list[str]:
    failures = []
    if not cv["valid"] or cv["held_out"] >= cv["control"]:
        failures.append("Held-out mean loss did not improve or a fold was invalid")
    stats = summary(winners)
    if not stats["valid"] or len(winners) != 6:
        return failures + ["No valid six-pair winner"]
    if stats["iou"] < 80:
        failures.append("Mean IoU below 80%")
    if stats["mae"] > 12:
        failures.append("Mean MAE above 12%")
    for field, limit in (("width", 5), ("name_top", 2), ("va_top", 2)):
        if stats[field] > limit:
            failures.append(f"Median {field} error above {limit} px")
    for style, rows in groups(winners, "palette").items():
        before = summary([r for r in controls if r["palette"] == style])
        after = summary(rows)
        if after["iou"] <= before["iou"] or after["mae"] >= before["mae"]:
            failures.append(f"{style} did not improve both metrics")
    baseline = {r["id"]: r for r in controls}
    for row in winners:
        old = baseline[row["id"]]
        if row["iou"] < old["iou"] - 2 or row["mae"] > old["mae"] + 1:
            failures.append(f"Clean pair {row['id']} exceeded regression limits")
    return failures


def regression_failures(before: list[dict], after: list[dict]) -> list[str]:
    if not before or {r["id"] for r in before} != {r["id"] for r in after}:
        return ["Missing independent regression evidence"]
    failures = []
    for field in ("dimensions", "palette"):
        prior = groups(before, field)
        expected = {"256x128", "512x128"} if field == "dimensions" else {"PINK", "GOLDEN"}
        if set(prior) != expected or set(groups(after, field)) != expected:
            failures.append(f"Missing independent evidence for {field}")
            continue
        for label, rows in groups(after, field).items():
            a, b = summary(prior[label]), summary(rows)
            if not a["valid"] or not b["valid"] or b["iou"] < a["iou"] or b["mae"] > a["mae"]:
                failures.append(f"Regression or invalid result in {field} {label}")
    return failures
