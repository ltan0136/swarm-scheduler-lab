"""Repair a released job-shop plan when one machine becomes unavailable."""

from __future__ import annotations

import argparse
import json
import math
import sys
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from typing import Any

# The Windows wheel prints DLL load notices. Keep stdout usable as a JSON stream.
with redirect_stdout(sys.stderr) if __name__ == "__main__" else nullcontext():
    from ortools.sat.python import cp_model

from .instances import Instance, load_ft06
from .policy import Policy
from .scheduling import InvalidSchedule, dispatch, validate

Row = dict[str, int]


def _key(row: Row) -> tuple[int, int]:
    return row["job"], row["operation"]


def review(instance: Instance, original: list[Row], proposed: list[Row],
           at: int, machine: int, until: int) -> dict[str, Any]:
    """Independently check histories, machine availability, and all original constraints."""
    validate(instance, original)
    makespan = validate(instance, proposed)["makespan"]
    before = {_key(row): row for row in original}
    moves = []
    for row in proposed:
        old = before[_key(row)]["start"]
        start = row["start"]
        if old < at:
            if start != old:
                raise InvalidSchedule("started operation moved")
        elif start < at:
            raise InvalidSchedule("new work starts before the decision")
        elif row["machine"] == machine and start < until:
            raise InvalidSchedule("new work on unavailable machine")
        if old != start:
            moves.append({"job": row["job"], "operation": row["operation"],
                          "before": old, "after": start})
    return {"makespan": makespan, "changes": len(moves),
            "shift": sum(abs(m["after"] - m["before"]) for m in moves),
            "moves": moves, "schedule": proposed}


def _delay_only(original: list[Row], at: int, machine: int, until: int) -> list[Row]:
    """Keep every sequence and prevent early starts. Propagate delays through both resources."""
    job_end: dict[int, int] = {}
    machine_end: dict[int, int] = {}
    rows = []
    for row in sorted(original, key=lambda r: (r["start"], _key(r))):
        j, m = row["job"], row["machine"]
        blocked_until = until if m == machine and row["start"] >= at else 0
        start = max(row["start"], job_end.get(j, 0), machine_end.get(m, 0), blocked_until)
        end = start + row["duration"]
        job_end[j] = machine_end[m] = end
        rows.append({**row, "start": start, "end": end})
    return sorted(rows, key=_key)


def recover(instance: Instance, original: list[Row], *, at: int, machine: int,
            duration: int, time_limit: float = 2.0) -> dict[str, Any]:
    """First let in-flight operations finish. Then compare delay-only and reordering."""
    prior = validate(instance, original)
    if (type(at) is not int or at < 0 or type(duration) is not int or duration < 1
            or type(machine) is not int or machine not in {r["machine"] for r in original}
            or not math.isfinite(time_limit) or time_limit <= 0):
        raise ValueError("invalid downtime or solve limit")
    stop = max([at] + [r["end"] for r in original if r["machine"] == machine
                       and r["start"] < at < r["end"]])
    until = stop + duration
    delayed = _delay_only(original, at, machine, until)
    fallback = review(instance, original, delayed, at, machine, until)
    result = {
        "instance": instance.to_dict(), "original": original, "initial_makespan": prior["makespan"],
        "decision": at, "machine": machine, "unavailable": [stop, until],
        "delay_only": fallback, "chosen": "delay_only", "optimized": None,
    }
    horizon = fallback["makespan"]
    if until > 10**12 or horizon * (len(original) + 1) > 10**15:
        raise ValueError("time scale too large")
    model = cp_model.CpModel()
    starts, ends, moved, machines = {}, {}, [], {}
    hints = {_key(r): r["start"] for r in delayed}
    for row in sorted(original, key=_key):
        key, m = _key(row), row["machine"]
        start = starts[key] = model.new_int_var(0, horizon, f"start_{key}")
        end = ends[key] = model.new_int_var(0, horizon, f"end_{key}")
        machines.setdefault(m, []).append(model.new_interval_var(start, row["duration"], end, str(key)))
        if key[1]:
            model.add(start >= ends[key[0], key[1] - 1])
        if row["start"] < at:
            model.add(start == row["start"])
        else:
            model.add(start >= (until if m == machine else at))
            changed = model.new_bool_var(f"moved_{key}")
            model.add(start != row["start"]).only_enforce_if(changed)
            model.add(start == row["start"]).only_enforce_if(changed.Not())
            moved.append(changed)
        model.add_hint(start, hints[key])
    for intervals in machines.values():
        model.add_no_overlap(intervals)
    finish = model.new_int_var(0, horizon, "makespan")
    model.add_max_equality(finish, list(ends.values()))
    # Every possible change count is smaller than the cost of one extra time unit.
    model.minimize(finish * (len(moved) + 1) + sum(moved))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    result["status"] = solver.status_name(status)
    if status == cp_model.UNKNOWN:
        return result
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"solver rejected a verified fallback: {result['status']}")
    schedule = [{**r, "start": solver.value(starts[_key(r)]),
                 "end": solver.value(ends[_key(r)])} for r in sorted(original, key=_key)]
    best = review(instance, original, schedule, at, machine, until)
    result["optimized"] = best
    if (best["makespan"], best["changes"]) < (fallback["makespan"], fallback["changes"]):
        result["chosen"] = "optimized"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="JSON with instance and optional schedule")
    parser.add_argument("--policy", type=Path, help="dispatch weights when there is no schedule")
    parser.add_argument("--at", type=int, required=True)
    parser.add_argument("--machine", type=int, required=True)
    parser.add_argument("--duration", type=int, required=True)
    parser.add_argument("--time-limit", type=float, default=2.0)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8")) if args.input else {}
    instance = Instance.from_dict(data["instance"]) if args.input else load_ft06()
    if "schedule" in data:
        if args.policy:
            parser.error("choose either a schedule or a dispatch policy")
        schedule = data["schedule"]
    else:
        policy = Policy.from_dict(json.loads(args.policy.read_text(encoding="utf-8"))) if args.policy else Policy()
        schedule = dispatch(instance, policy)
    print(json.dumps(recover(instance, schedule, at=args.at, machine=args.machine,
                             duration=args.duration, time_limit=args.time_limit), indent=2))


if __name__ == "__main__":
    main()
