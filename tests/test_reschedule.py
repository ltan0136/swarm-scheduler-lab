from copy import deepcopy

import pytest

from swarm_scheduler_lab.instances import Instance, Operation, make_datasets
from swarm_scheduler_lab.policy import Policy
from swarm_scheduler_lab.reschedule import recover, review
from swarm_scheduler_lab.scheduling import InvalidSchedule, dispatch, validate


def tiny():
    return Instance("fixture", ((Operation(0, 2), Operation(1, 1)),
                                (Operation(1, 2), Operation(0, 1))))


def test_nonpreemptive_pause_and_frozen_prefix():
    instance = tiny()
    schedule = dispatch(instance, Policy())
    copy = deepcopy(schedule)
    result = recover(instance, schedule, at=1, machine=0, duration=3)
    assert schedule == copy
    assert result["unavailable"] == [2, 5]
    assert result["status"] == "OPTIMAL"
    assert result["optimized"]["makespan"] == 6
    assert result["optimized"]["schedule"][0] == schedule[0]
    for mode in ["optimized", "delay_only"]:
        check = result[mode]
        assert validate(instance, check["schedule"])["makespan"] == check["makespan"]
        assert all(m["before"] >= 1 and m["after"] >= 1 for m in check["moves"])


def test_boundary_and_audit_rejects_rewriting_history():
    instance = tiny()
    schedule = dispatch(instance, Policy())
    r = recover(instance, schedule, at=0, machine=0, duration=2)
    assert r["unavailable"] == [0, 2]
    with pytest.raises(InvalidSchedule, match="unavailable"):
        review(instance, schedule, schedule, 0, 0, 2)
    with pytest.raises(InvalidSchedule, match="started"):
        review(instance, schedule, r["delay_only"]["schedule"], 1, 0, 2)
    with pytest.raises(InvalidSchedule, match="before"):
        review(instance, r["delay_only"]["schedule"], schedule, 1, 0, 2)
    assert r["optimized"]["makespan"] == 5
    assert r["chosen"] == "optimized"


def test_checked_fallback_and_no_unnecessary_churn_after_completion():
    for instance in make_datasets(11, jobs=4, machines=4, test_count=4)["test"]:
        schedule = dispatch(instance, Policy())
        r = recover(instance, schedule, at=9, machine=1, duration=12, time_limit=1e-9)
        assert r["chosen"] == "delay_only"
        assert all(m["after"] >= m["before"] for m in r["delay_only"]["moves"])
        settled = recover(instance, schedule, at=10000, machine=1, duration=12)
        assert settled["delay_only"]["changes"] == 0
        assert settled["chosen"] == "delay_only"


@pytest.mark.parametrize("machine,duration", [(9, 5), (False, 5), (1, 0), (1, -1)])
def test_bad_outage(machine, duration):
    with pytest.raises(ValueError):
        recover(tiny(), dispatch(tiny(), Policy()), at=0, machine=machine, duration=duration)
