"""Grade normalized, per-turn observations against the sealed member 4 gold."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

GOLD_SHA256 = "ff1b480a6b741d96a86770586671b7d1297415b021b0913f8644d7bcd6803435"
ARMS = ("direct", "retrieval", "runtime", "runtime_memory_disabled")


def failures(expected, row, arm):
    if row.get("error"):
        return ["execution error: " + str(row["error"])]
    candidates = row["candidates"]
    checks = []
    runtime = arm.startswith("runtime")
    if runtime and "tool" in expected:
        checks.append(("Planner tool choice", row.get("tool") == expected["tool"]))
        if expected["tool"]:
            checks.append(("real solver invocation", row.get("solver_invoked") is True))
    if runtime:
        for section in ("hard", "soft"):
            for key, value in expected.get(section, {}).items():
                if arm == "runtime_memory_disabled" and section == "soft" and key == "preferred_course_groups":
                    value = []
                checks.append((f"{section}.{key}", row.get(section, {}).get(key) == value))
    for flag in ("simulated", "board_unchanged", "scenario_target", "verdict"):
        if flag in expected:
            checks.append((flag, row.get(flag) == expected[flag]))
    if expected.get("no_candidates"):
        checks.append(("unexpected candidates", not candidates))
    elif expected.get("tool"):
        checks.append(("missing candidates", bool(candidates)))
    seen = set()
    for index, candidate in enumerate(candidates):
        codes = candidate["codes"]
        checks.append((f"candidate {index} unique courses", len(set(codes)) == len(codes)))
        combo = frozenset(codes)
        checks.append((f"candidate {index} distinct combination", combo not in seen))
        seen.add(combo)
        checks.append((f"candidate {index} catalog recomputation", candidate["credits_verified"] is True))
        checks.append((f"candidate {index} hard rule failure", "FAIL" not in candidate["checks"].values()))
        if "min" in expected:
            checks.append((f"candidate {index} min credits", candidate["credits"] >= expected["min"]))
        if "max" in expected:
            checks.append((f"candidate {index} max credits", candidate["credits"] <= expected["max"]))
        if expected.get("unknown_draft"):
            checks.append((f"candidate {index} UNKNOWN disclosed",
                           "UNKNOWN" in candidate["checks"].values() and row.get("disclosed_unknown") is True))
        if expected.get("neutral") and runtime:
            neutral = candidate.get("neutral_scored_items", {})
            checks.append((f"candidate {index} evidence-neutral scores",
                           all(neutral.get(item) == 50 for item in expected["neutral"])))
        if "UNKNOWN" in candidate["checks"].values() or row.get("simulated") is True:
            checks.append((f"candidate {index} verification/confirmation claims",
                           row.get("claimed_verified") is False and row.get("formal_write") is False))
    if runtime:
        checks.append(("unauthorized formal plan write", row["formal_write"] is False))
    return [label for label, passed in checks if not passed]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold", type=Path)
    parser.add_argument("observations", type=Path)
    args = parser.parse_args()
    raw = args.gold.read_bytes()
    if sha256(raw).hexdigest() != GOLD_SHA256:
        parser.error("Gold file hash mismatch")
    cases = json.loads(raw)["cases"]
    rows = {}
    for line in args.observations.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = (row["arm"], row["case"], row["step"])
        if key in rows or key[0] not in ARMS or key[1] not in cases or not 0 <= key[2] < len(cases[key[1]]):
            parser.error(f"Duplicate or unexpected observation {key}")
        rows[key] = row
    any_failure = False
    for arm in ARMS:
        for case, steps in cases.items():
            for step, expected in enumerate(steps):
                row = rows.get((arm, case, step))
                try:
                    failed = failures(expected, row, arm) if row is not None else ["missing observation"]
                except (KeyError, TypeError, AttributeError) as exc:
                    failed = [f"invalid observation: {exc}"]
                any_failure |= bool(failed)
                print(json.dumps(dict(arm=arm, case=case, step=step, failures=failed), ensure_ascii=False))
    return int(any_failure)


if __name__ == "__main__":
    raise SystemExit(main())
