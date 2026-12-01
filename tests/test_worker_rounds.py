"""
bd dgn: solve() exposes the per-worker amplitude-amplification ROUND log.

``result.worker_rounds`` -- one list per portfolio worker (index == worker_id,
aligned with ``worker_histories``), one entry per ctg round:
``(j, oracles, improved, value, stage)``. A fault-tolerant cost model needs the
round LENGTHS (code distance / T-factory level follow the longest round, the
repeat cost each round's length); the incumbent history alone only bounds them.

The log is pure instrumentation: nothing about the search may change.
"""
import json
import math
import random

import pytest

from cbqs import Model, MAXIMIZE


N = 24
SEED = 11
WORKERS = 3


def _build_model(seed=SEED, num_workers=WORKERS, track_history=True, covering=False):
    rng = random.Random(1234)
    m = Model()
    xs = m.add_variables(N)
    x = [xs[i] for i in range(N)]
    weights = [rng.randint(1, 9) for _ in range(N)]
    values = [rng.randint(1, 9) for _ in range(N)]
    m.add_constraint(sum(weights[i] * x[i] for i in range(N)) <= sum(weights) // 2)
    if covering:
        # 0^n violates this -> the run starts infeasible and walks
        # stage 1 (find feasible) -> stage 2 (tighten, fixed j=1) -> stage 3.
        m.add_constraint(sum(x[i] for i in range(N)) >= 3)
    m.set_objective(sum(values[i] * x[i] for i in range(N)), sense=MAXIMIZE)
    m.close()
    m.seed = seed
    m.set_param('num_workers', num_workers)
    m.set_param('track_history', track_history)
    return m


@pytest.fixture(scope="module", params=[False, True], ids=["feasible_start", "infeasible_start"])
def result(request):
    return _build_model(covering=request.param).solve()


def test_one_log_per_worker_aligned_with_histories(result):
    assert len(result.worker_rounds) == WORKERS == len(result.worker_histories)
    assert all(len(rounds) > 0 for rounds in result.worker_rounds)


def test_entry_schema(result):
    for rounds in result.worker_rounds:
        for entry in rounds:
            assert isinstance(entry, tuple) and len(entry) == 5
            j, oracles, improved, value, stage = entry
            assert isinstance(j, int) and j >= 0
            assert oracles == 2 * j + 1
            assert isinstance(improved, bool)
            assert value is None or isinstance(value, int)
            assert stage in (1, 2, 3)


def test_oracle_sum_is_the_worker_oracle_count(result):
    """sum(2j+1 over a worker's rounds) is that worker's cumulative oracle count.

    result.oracle_calls is the max over workers of ctx->oracle_count; the exact
    per-worker equality is pinned in C (test_searchlib.c::test_round_log) and,
    here, by the history-stamp alignment test below."""
    totals = [sum(r[1] for r in rounds) for rounds in result.worker_rounds]
    assert max(totals) == result.oracle_calls


def test_history_entries_are_the_improved_rounds_with_a_value(result):
    """A worker's history == its (improved and value is not None) rounds, each
    stamped with the cumulative oracle count at the END of that round. The
    history callback collapses a repeat of the previous logged value
    (SearchLib.pyx _history_callback_fn); mirror that here."""
    assert any(result.worker_histories)
    for rounds, stream in zip(result.worker_rounds, result.worker_histories):
        cum, logged = 0, []
        for j, oracles, improved, value, stage in rounds:
            cum += oracles
            if improved and value is not None and (not logged or logged[-1][0] != value):
                logged.append((value, cum))
        assert logged == [(v, o) for (v, o, *_) in stream]


def test_j_respects_the_grover_schedule(result):
    """j <= ceil(1.2^rounds_since_improvement); stage-2 rounds are fixed j == 1."""
    for rounds in result.worker_rounds:
        since = 0
        for j, oracles, improved, value, stage in rounds:
            if stage == 2:
                assert j == 1
            else:
                assert j <= math.ceil(1.2 ** since)
            since = 0 if improved else since + 1


def test_infeasible_start_logs_all_three_stages():
    r = _build_model(covering=True).solve()
    stages = {e[4] for rounds in r.worker_rounds for e in rounds}
    assert stages == {1, 2, 3}
    for rounds in r.worker_rounds:
        # no objective-valued incumbent before the first feasible point
        assert rounds[0][4] == 1
        first_feasible = next(i for i, e in enumerate(rounds) if e[2] and e[3] is not None)
        assert all(e[3] is None for e in rounds[:first_feasible])


def test_log_does_not_perturb_the_search():
    """track_history gates the log; the trajectory must be identical without it."""
    for covering in (False, True):
        for workers in (1, WORKERS):
            on = _build_model(covering=covering, num_workers=workers).solve()
            off = _build_model(covering=covering, num_workers=workers, track_history=False).solve()
            assert off.worker_rounds == []
            assert on.objective == off.objective
            assert on.oracle_calls == off.oracle_calls
            assert on.final_incumbents == off.final_incumbents
            # every candidate every worker generated: same counts, flips, decisions
            assert on.branch_diagnostics["per_worker"] == off.branch_diagnostics["per_worker"]
            if workers == 1:
                # The returned ARRAY is only pinned single-worker: with P > 1 two
                # workers reaching the same objective race for global_opt (strict
                # improvement, first publisher wins), with or without the log.
                assert list(on.solution) == list(off.solution)


def test_log_is_seed_deterministic():
    a = _build_model(num_workers=1).solve()
    b = _build_model(num_workers=1).solve()
    assert a.worker_rounds == b.worker_rounds and a.worker_rounds[0]
    # single worker: oracle_calls IS that worker's count, so the sum is exact
    assert sum(e[1] for e in a.worker_rounds[0]) == a.oracle_calls


@pytest.mark.parametrize("covering", [False, True], ids=["feasible_start", "infeasible_start"])
def test_oracle_sum_per_worker_via_run_sampling(covering):
    """PER worker: sum(2j+1 over the log) == that worker's own ctx->oracle_count.

    solve() only exposes the max over workers, so drive run_sampling directly
    (the tests/test_determinism.py pattern): r[1] is the worker's oracle count,
    r[10] its round log."""
    from cbqs.SearchLib import run_sampling
    m = _build_model(covering=covering, num_workers=1)
    m.solve()  # populates the C model_t budget/phase fields run_sampling reads
    for worker_id in range(WORKERS):
        m.reset()
        m.manual_initial(0, [0] * N)
        r = run_sampling(m, None, [1], True, 0.0, worker_id)
        assert r[10], "expected a non-empty round log"
        assert sum(e[1] for e in r[10]) == r[1]


def test_satisfy_log_spans_the_delta_passes():
    """SATISFY calls ctg once per delta on ONE ctx: the log and the oracle
    count accumulate together, so the sum invariant still holds."""
    m = Model()
    xs = m.add_variables(8)
    m.add_constraint(sum(xs[i] for i in range(8)) >= 3)
    m.add_constraint(sum(xs[i] for i in range(8)) <= 5)
    m.close()
    m.seed = SEED
    m.set_param('num_workers', 1)
    r = m.solve()
    (rounds,) = r.worker_rounds
    assert rounds and sum(e[1] for e in rounds) == r.oracle_calls
    assert {e[4] for e in rounds} == {1}


def test_to_dict_round_trips(result):
    d = json.loads(json.dumps(result.to_dict()))
    assert [[tuple(e) for e in rounds] for rounds in d["worker_rounds"]] == result.worker_rounds


def test_round_stats(result):
    s = result.round_stats()
    js = [e[0] for rounds in result.worker_rounds for e in rounds]
    total = sum(2 * j + 1 for j in js)
    assert s["max_j"] == max(js)
    assert s["max_j_per_worker"] == [max(e[0] for e in rounds) for rounds in result.worker_rounds]
    assert s["oracles"] == total
    assert sum(s["oracles_by_j"].values()) == total
    assert s["oracle_share_j0"] == pytest.approx(js.count(0) / total)
