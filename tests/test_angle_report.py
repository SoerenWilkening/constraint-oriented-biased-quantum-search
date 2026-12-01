"""bd hj6: the result reports the rotation angle CBQS actually SIMULATED.

``result.branch_diagnostics["angle_precision"][phase]`` (also
``result.to_dict()["angle_precision"]``) carries, per phase, the exact base
angle and the quantised angle the bd a0w lever applied, read back from the
worker's solver context through the real C ``BranchingFunction``.
``cbqs.phase_params.quantize_angle`` is the C ``branch_quantize_angle`` itself,
for the cases a single angle cannot describe (weights, dither, schedules).
"""
import math
import random

import pytest

pytest.importorskip("cbqs")

from cbqs.Model import Model
from cbqs.Constants import MAXIMIZE
from cbqs.phase_params import angle_precision_bits, quantize_angle

PHASES = ("sat", "opt_sat", "opt")


def _knapsack(n, seed=0):
    """Linear knapsack shaped like the external reproducer (real.py)."""
    rng = random.Random(seed)
    p = [rng.randint(1, 1000) for _ in range(n)]
    w = [rng.randint(1, 1000) for _ in range(n)]
    m = Model()
    x = m.add_variables(n)
    m.add_constraint(sum(x[i] * w[i] for i in range(n)) <= sum(w) // 2)
    m.set_objective(sum(x[i] * p[i] for i in range(n)), MAXIMIZE)
    m.close()
    return m


def _solve(n=40, M=200, workers=1, seed=7, **params):
    m = _knapsack(n)
    m.seed = seed
    for k, v in dict(M=M, num_workers=workers, stopping_time=60, **params).items():
        m.set_param(k, v)
    return m.solve()


def _report(**kw):
    return _solve(**kw).branch_diagnostics["angle_precision"]


def test_golden_bias5_lever_off():
    """NORTHSTAR §8 golden: bias=5 -> value 6/7, flip prob 1/7; OFF is explicit."""
    rep = _report(branching_bias=5.0)
    assert set(rep) == set(PHASES)
    for ph in PHASES:
        r = rep[ph]
        assert r["enabled"] is False
        assert r["eps"] is None and r["bits"] is None and r["grid_spacing"] is None
        assert r["uniform"] is True and r["non_uniform_reason"] is None
        assert r["bias"] == 5.0
        assert r["value_exact"] == 6.0 / 7.0
        assert r["p_flip_exact"] == pytest.approx(1.0 / 7.0, rel=1e-14)
        assert r["theta_exact"] == pytest.approx(2 * math.asin(math.sqrt(1 / 7)), rel=1e-14)
        # OFF: quantised IS exact, bit-for-bit
        for k in ("value", "theta", "p_flip"):
            assert r[k + "_quantised"] == r[k + "_exact"]


def test_default_bias_is_n_over_4():
    """close() auto-sets bias = n/4; the report shows what the C actually got."""
    assert _report(n=40)["opt"]["bias"] == 10.0


def test_radius_resolves_to_bias():
    r = _report(n=40, opt_branching_radius=2.0)
    assert r["opt"]["bias"] == 40 / 2.0 - 2
    assert r["opt"]["p_flip_exact"] == pytest.approx(2.0 / 40, rel=1e-12)
    assert r["sat"]["bias"] == 10.0


def test_reproducer_n500_exact_vs_quantised():
    """The external pipeline's instance: n=500, bias=n/4, eps=0.30*theta/2.

    theta/(2*eps) = 1/0.30 = 3.33 -> rounds to 3 -> theta_q = 0.9*theta.
    Exact flip prob 1/127 = 0.00787; simulated sin^2(0.45*theta) = 0.00638.
    """
    n = 500
    bias = n / 4
    theta = 2 * math.asin(math.sqrt(1 / (bias + 2)))
    eps = 0.30 * theta / 2
    res = _solve(n=n, M=50, branching_bias=bias, angle_precision_eps=eps)
    for ph in PHASES:
        r = res.branch_diagnostics["angle_precision"][ph]
        assert r["enabled"] is True and r["dither"] is False and r["uniform"] is True
        assert r["eps"] == eps
        assert r["grid_spacing"] == 2 * eps
        assert r["bits"] == angle_precision_bits(eps)
        assert math.ceil(r["bits"]) == 6
        assert r["bias"] == bias
        assert r["theta_exact"] == pytest.approx(theta, rel=1e-13)
        assert r["p_flip_exact"] == pytest.approx(1 / 127, rel=1e-13)
        assert r["theta_quantised"] == pytest.approx(0.9 * theta, rel=1e-13)
        assert r["p_flip_quantised"] == pytest.approx(math.sin(0.45 * theta) ** 2, rel=1e-13)
        assert round(r["p_flip_exact"], 4) == 0.0079
        assert round(r["p_flip_quantised"], 4) == 0.0064
        # the reported angle reproduces the simulated probability
        assert math.sin(r["theta_quantised"] / 2) ** 2 == pytest.approx(
            r["p_flip_quantised"], rel=1e-13)
        # ...and equals what the C quantiser returns for the exact value
        assert quantize_angle(r["value_exact"], eps) == r["value_quantised"]
    assert res.to_dict()["angle_precision"] == res.branch_diagnostics["angle_precision"]


def test_to_dict_carries_report_when_off():
    res = _solve()
    d = res.to_dict()["angle_precision"]
    assert d == res.branch_diagnostics["angle_precision"]
    assert d["opt"]["enabled"] is False
    import json
    json.dumps(d)
    # per-worker counters stay pure counters (pooling code sums them)
    assert all("angle_precision" not in w for w in res.branch_diagnostics["per_worker"])


def test_quantize_angle_matches_documented_formula_dense():
    """quantize_angle IS the C function; pin the documented formula against it."""
    for eps in (1e-4, 0.013, 0.05, 0.3, 0.5):
        for k in range(1, 4000):
            value = k / 4000.0
            theta = 2 * math.asin(math.sqrt(1 - value))
            theta_q = 2 * eps * math.floor(theta / (2 * eps) + 0.5)
            want = min(max(1 - math.sin(theta_q / 2) ** 2, 1e-9), 1 - 1e-9)
            assert quantize_angle(value, eps) == pytest.approx(want, abs=1e-13)


def test_quantize_angle_dither_is_per_index_and_bounded():
    value, eps = 1 - 1 / 127, 0.02
    theta = 2 * math.asin(math.sqrt(1 - value))
    outs = [quantize_angle(value, eps, dither=True, index=i) for i in range(200)]
    assert len(set(outs)) > 150
    for v in outs:
        th = 2 * math.asin(math.sqrt(1 - v))
        assert abs(th - theta) <= eps * (1 + 1e-9)
    assert quantize_angle(value, eps, True, 3) == quantize_angle(value, eps, True, 3)


def test_quantize_angle_off_is_identity():
    for eps in (None, 0, -1.0):
        assert quantize_angle(6 / 7, eps) == 6 / 7


@pytest.mark.parametrize("params,phase,needle", [
    (dict(angle_precision_eps=0.02, angle_precision_dither=True), "opt", "dither"),
    (dict(opt_branching_weights=[0.1 * (i % 3 - 1) for i in range(40)]), "opt", "weights"),
    (dict(opt_radius_schedule_r_start=4.0, opt_radius_schedule_r_end=2.0), "opt", "schedule"),
])
def test_non_uniform_cases_are_flagged(params, phase, needle):
    r = _report(**params)[phase]
    assert r["uniform"] is False
    assert needle in r["non_uniform_reason"]
    assert r["value_exact"] is not None  # the theta_i == 0 base is still reported
    if needle == "dither":
        assert r["theta_quantised"] is None and r["p_flip_quantised"] is None


def test_weights_only_flag_their_own_phase():
    r = _report(opt_branching_weights=[0.1] * 40)
    assert r["sat"]["uniform"] is True and r["opt"]["uniform"] is False


def test_realized_flip_rate_tracks_quantised_not_exact():
    """Empirical: the opt-phase realized radius ratio (quantised/exact arm)
    matches the REPORTED p_flip ratio -- i.e. the report describes the sampler."""
    n, r_target = 200, 4.0
    theta = 2 * math.asin(math.sqrt(r_target / n))
    eps = 0.30 * theta / 2  # same rule as the pipeline -> theta_q = 0.9*theta
    common = dict(n=n, M=800, workers=4, seed=1, branching_radius=r_target,
                  opt_switch_oracles=0)
    exact = _solve(**common).branch_diagnostics
    quant = _solve(angle_precision_eps=eps, **common).branch_diagnostics
    if not (exact["opt_candidates"] and quant["opt_candidates"]):
        pytest.skip("no opt-phase candidates under the capped budget")
    rep = quant["angle_precision"]["opt"]
    predicted = rep["p_flip_quantised"] / rep["p_flip_exact"]
    assert predicted == pytest.approx(0.81, abs=0.01)  # distinguishable from 1.0
    realized = quant["radius_mean"] / exact["radius_mean"]
    assert realized == pytest.approx(predicted, rel=0.1)


def test_collapse_cliff_fields_consistent():
    """bd 0pz: eps slightly > theta rounds the grid angle to 0; the C clamps
    the value to 1 - 1e-9. The reported theta must be the clamped angle the
    sampler applies (not 0), and ``collapsed`` must flag the cliff."""
    n = 40
    theta = 2 * math.asin(math.sqrt(1 / (n / 4 + 2)))
    res = _solve(n=n, M=50, angle_precision_eps=theta * 1.01)
    for ph in PHASES:
        r = res.branch_diagnostics["angle_precision"][ph]
        assert r["collapsed"] is True
        assert r["p_flip_quantised"] == pytest.approx(1e-9, rel=1e-6)
        assert r["theta_quantised"] > 0
        assert math.sin(r["theta_quantised"] / 2) ** 2 == pytest.approx(
            r["p_flip_quantised"], rel=1e-6)
    d = res.to_dict()["angle_precision"]
    assert d["opt"]["collapsed"] is True


@pytest.mark.parametrize("params", [dict(), dict(angle_precision_eps=0.02)])
def test_not_collapsed_away_from_cliff(params):
    res = _solve(**params)
    for ph in PHASES:
        assert res.branch_diagnostics["angle_precision"][ph]["collapsed"] is False
    assert res.to_dict()["angle_precision"]["opt"]["collapsed"] is False


def test_collapsed_is_none_under_dither():
    r = _report(angle_precision_eps=0.02, angle_precision_dither=True)["opt"]
    assert r["collapsed"] is None
