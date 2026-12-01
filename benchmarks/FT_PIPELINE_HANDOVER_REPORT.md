# Report to the FT-cost pipeline (`quantum-advantad-experiments/pipeline/run.py`)

2026-12-01, branch `feat/northstar-m0`. bd `dgn` (items 1+2), `hj6` (item 3, API), `alr` (item 3, recommendation).
All three requests are delivered. The search itself is unchanged: objective, solution, oracle counts and
`(value, oracle)` histories are byte-identical with the new log on or off.

## 1. Per-round log — `result.worker_rounds`

One list per worker, same order as `worker_histories`. Each entry is one amplitude-amplification round:

```python
(j, oracles, improved, value, stage)
```

- `oracles` is the `2*j + 1` actually charged. Per worker, `sum(oracles)` equals that worker's oracle count
  on every exit path (budget, stop request, wall cap).
- `improved`: the round accepted a candidate (the condition that restarts the schedule).
- `value`: the worker's incumbent objective after the round, same sign convention as `worker_histories`;
  `None` while it holds no feasible objective-valued point.
- `stage`: 1 = find first feasible, 2 = tightening (fixed `j = 1`), 3 = optimise.
- `result.round_stats()` returns `max_j`, `max_j_per_worker`, `oracles`, `oracles_by_j`, `oracle_share_j0`.
- Present whenever `track_history` is on (the default); also in `to_dict()["worker_rounds"]`.
- A worker's history is its rounds with `improved and value is not None`, stamped at the cumulative oracle
  count, except that the history drops a repeat of the previous value. The round log keeps those.

Your 500-item instance (seed 1, M = 2000, 12 workers, `cbqs_run` parameters), real solver:

| | max j | oracle share, j <= 4 | oracle share, j = 0 |
|---|---|---|---|
| Pipeline gap bound | <= 51 | – | – |
| `sim.py` | 10 | 98% | 15% |
| Real, up to target 20527 | 11 | 95.9% | 14.5% |
| Real, full run (24,000 calls) | 18 | 91.7% | 13.2% |

Max j per worker over the full run: `[11, 10, 11, 8, 18, 11, 14, 7, 11, 8, 8, 7]`. The j = 18 round came
after the target was reached. So the bound of 51 is loose by about 3-5x, but `j_max` is 11-18 here, not 10:
size the factory from `round_stats()["max_j"]` of the run you cost, not from `sim.py`.

## 2. Rounds with j = 0 — confirmed, with conditions

A `j = 0` round is exactly one classical draw from the biased sampler, charged 1, accepted by a plain
threshold test (`opt_sample_count` = `4j^2 + 1`, `cbqs/src/solver.c:363-368`, same in all three phases).
They are marked by `j == 0` in the log; `round_stats()["oracle_share_j0"]` gives their share.

A hybrid cost model must respect:

- **Same sampler.** The draw is sequential and constraint-conditioned (look-ahead forces variables), not a
  product distribution. The classical side needs the same bias, variable order, weights, quantised angles
  and current incumbent.
- **Not free.** One sampler pass plus one evaluation per round; price it as classical work.
- **Re-price after the fact only.** A `j = 0` round still advances the schedule and counts toward `M`.
- **They can accept.** They update the incumbent and cannot be dropped.
- **Only stages 1 and 3.** Stage 2 has fixed `j = 1`.
- **Wall-cap edge.** A round entered after `stopping_time` expired draws zero samples and is still charged 1
  (at most one per worker).

The 13-15% share is a property of this short, improvement-rich run, not a constant. The share is capped at
25% (a round right after an improvement has P(j=0) = 1/2) and falls toward 0 in long stalls (about 3% after
16 rounds without improvement).

## 3. Angle grid

### What is exposed

```python
r = m.solve()
a = r.branch_diagnostics["angle_precision"]["opt"]   # or "sat" / "opt_sat"
assert a["uniform"], a["non_uniform_reason"]
theta_for_circuit = a["theta_quantised"]             # == a["theta_exact"] when a["enabled"] is False
p_flip_simulated  = a["p_flip_quantised"]
```

- Grid: `theta_q = 2*eps * round(theta / (2*eps))`, on theta itself, origin 0, spacing `2*eps`,
  round-half-away-from-zero; `theta = 2*asin(sqrt(p_flip))`.
- Other keys: `enabled`, `eps`, `dither`, `bits`, `grid_spacing`, `bias` (read back from the solver),
  `value_exact/theta_exact/p_flip_exact`, `value_quantised`.
- `uniform` is False with per-variable weights, dither, a scheduled radius or a SATISFY solve. Then use
  `cbqs.phase_params.quantize_angle(value, eps, dither=False, index=0)`, which calls the C quantiser.
- Your instance (n = 500, bias 125, eps = 0.30*theta/2): exact theta 0.177705, p 0.007874; simulated theta
  0.159935 (= 0.9 x exact), p 0.006381.
- Clamp (bd 0pz): the C clamps the value to [1e-9, 1-1e-9]. When that binds, `theta_quantised` is the clamped
  angle the sampler applies (`2*asin(sqrt(p_flip_quantised))`), so `sin^2(theta_quantised/2) == p_flip_quantised`
  always. `collapsed` is True iff the grid rounded the angle to zero (eps > theta: p_flip_quantised = 1e-9,
  effectively forced greedy); False otherwise, None under dither.

### Recommendation: smallest safe precision

Write rho = theta_q / theta (flip probability scales as rho^2), with `theta = 2*asin(sqrt(1/(n/4 + 2)))`.

1. **Hard floor.** If eps > theta the rotation rounds to zero and the search makes no progress.
2. **No flat region above it.** Oracle calls to a target move smoothly with rho, by up to about
   1.6 * |rho - 1|. The sign depends on the regime: near the optimum a too-large angle costs; far from it
   (n >= 1000 at M = 2000) a too-small angle costs.
3. **Minimum:** eps <= theta/8, i.e. `b_min(n) = ceil(log2(pi/theta)) + 2` bits. Calls within about +-20%.
4. **Recommended:** eps <= theta/16, i.e. `b_min + 1` bits. Calls within about +-10%.
5. **Preferred over more bits:** choose the grid you cost, run CBQS with `angle_precision_eps = pi/2^(b+1)`
   for that integer b, and put `theta_quantised` (and `pi - theta_quantised`) in the circuit. The oracle
   count is then exact for that circuit and a coarser grid is acceptable.

| n | theta | collapse below (bits) | b_min | recommended | pipeline today |
|---|---|---|---|---|---|
| 100 | 0.3873 | 3 | 6 | 7 | 5 |
| 500 | 0.1777 | 4 | 7 | 8 | 6 |
| 1000 | 0.1261 | 4 | 7 | 8 | 7 |
| 3000 | 0.0729 | 5 | 8 | 9 | 8 |
| 10^4 | 0.0400 | 6 | 9 | 10 | 9 |

- Your "flat down to 5 bits at n = 500" is consistent: on the dyadic grid 4, 5 and 6 bits are the same
  angle there, and effects for rho in [0.9, 1.1] are <= 4% at n = 500, below what 4 seeds resolve.
- Your current setting simulates rho = 0.90 but costs 6 bits, whose dyadic grid gives rho = 1.105.
- Measured: n = 100-2000, knapsack, bias = n/4, M = 2000, 12 workers (up to 32 instance-seed cells per arm).
  n = 3000 and 10^4 are extrapolated. Other M, other instance families and dither were not tested.
- The study ran on a solver 11 commits older; a subset (n = 500, 1000) re-run on the current solver
  reproduces it within noise.
- Details: `benchmarks/ANGLE_PRECISION_VS_N_FINDINGS.md`, driver `benchmarks/run_alr_precision_vs_n.py`.

## Your two observations

- **(i) Greedy start:** not acted on. The study's warm-start arm at n = 500 behaves like the near-optimum
  cold runs, so the precision recommendation does not change.
- **(ii) Sharing the incumbent:** not acted on; it is a different algorithm. Side finding: `bias = n/4` is
  not tuned for this budget at n >= 1000 (rho = 1.2 needs 0.84x / 0.77x the calls at n = 1000 / 2000).

## Verification

Final merged tree: Python 1137 passed, 0 skipped; C suite 70/70; ASan 70/70; TSan pass. The per-round log
went through the core-change review (code passed; two extra tests it required are in).

Follow-up (bd 0pz): a 4-thread thread-sanitizer test now runs with the log enabled, and `tests/test_stress.py`
passes. Not covered: the periodic stop check (`SearchLib.c`, `(rounds & 255) == 0`) cutting an improving round
has no test. It is reachable only by an asynchronous stop (signal or deadline) landing mid-round on the 256th
round since the last improvement, so no deterministic test can drive it; by source reading such a round is
logged `improved=True, value=None` and the oracle sum still holds.
