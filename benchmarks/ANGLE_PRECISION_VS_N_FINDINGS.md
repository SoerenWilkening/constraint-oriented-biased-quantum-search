# bd alr — smallest safe angle precision as a function of n (knapsack, bias = n/4)

**Bead:** `alr`. **Date:** 2026-12-01. **Driver:** `benchmarks/run_alr_precision_vs_n.py`.
**Raw results:** `benchmarks/alr_precision_vs_n/*.jsonl` (one line per solve) + `summary.json`.
**Scope:** the external FT cost pipeline's CBQS call (`pipeline/run.py::cbqs_run`): knapsack, profits/weights
uniform 1..100, ratio-sorted, capacity `sum(w)//2`, MAXIMIZE, `branching_bias = n/4`, 12 workers, `M = 2000`,
cold start (empty solution). No solver code was changed.

Notation: `θ(n) = 2·asin(√(1/(n/4+2))) ≈ 4/√(n+8)`; `ε` = `angle_precision_eps`; `x = ε/θ`;
`ρ = θ_q/θ` (quantised over exact angle); flip probability `p = sin²(θ/2)`, so `p_q/p ≈ ρ²` and the
effective radius `r = n·p` scales by the same `ρ²`. "b bits" = dyadic grid of spacing `π/2^b` on `[0, π]`,
i.e. `ε = π/2^(b+1)` (the convention of `phase_params.angle_precision_bits`).

## 0. Recommendation

**The real constraint is the realised flip probability (radius), not the bit count.** There is a hard
floor (the collapse cliff) and, above it, **no plateau**: oracle calls to a target move smoothly with `ρ`,
by up to about `1.6 × |ρ − 1|` (either sign, depending on n and on how deep the target is). a0w's "the only
requirement is not rounding to zero" does **not** carry over to an oracle-calls-to-target metric.

| | rule | in `ε` | dyadic bits | guarantees | measured consequence |
|---|---|---|---|---|---|
| hard floor | not collapsed | `ε < θ` (`c = 1`) | `b ≥ b_c(n) = ⌈log₂(π/θ)⌉ − 1` | `θ_q ≠ 0`; `ρ ∈ (0.67, 2]`, radius ×0.44…×4 | below: zero progress. At the floor: calls ×0.4…×3.3, hard targets missed |
| **minimum** | `ε ≤ θ/8` | `c = 1/8` | **`b_min(n) = ⌈log₂(π/θ)⌉ + 2 = b_c + 3`** | `\|ρ−1\| ≤ 12.5 %`, `p_q/p ∈ [0.77, 1.27]` | calls within about ±20 % of exact (≤ 16 % measured at `\|ρ−1\| = 0.10`) |
| **recommended** | `ε ≤ θ/16` | `c = 1/16` | **`b_rec(n) = ⌈log₂(π/θ)⌉ + 3 = b_c + 4`** | `\|ρ−1\| ≤ 6.25 %`, `p_q/p ∈ [0.88, 1.13]` | calls within about ±10 % of exact (≤ 8 % measured at `\|ρ−1\| = 0.05`, every n) |

Closed form: `log₂(π/θ(n)) ≈ ½·log₂(n+8) − 0.35`, so
**`b_min(n) = ⌈½·log₂(n+8) − 0.35⌉ + 2`, `b_rec = b_min + 1`**; +1 bit per 4× in n. Each extra bit halves the
worst-case angle error and, to first order, the worst-case shift of the oracle count. Equivalently, for a
tolerated relative radius error `δ`: `ε = δ·θ/2`, `bits = log₂(π/(δ·θ))` — this is the pipeline's existing
formula with `X = δ`; the finding is that `X = 0.30` is too loose to call the oracle count unchanged
(`X = 0.25` is `c = 1/8`, `X = 0.125` is `c = 1/16`).

| n | θ (rad) | `log₂(π/θ)` | cliff `b_c` | `b_min` (actual ρ) | `b_rec` (actual ρ) | smallest b with ρ ∈ [0.9, 1.1] | pipeline today: `⌈log₂(π/(0.30·θ))⌉` |
|---|---|---|---|---|---|---|---|
| 100 | 0.3873 | 3.02 | 3 | 6 (1.014) | 7 (1.014) | 3 (1.014) | 5 |
| 500 | 0.1777 | 4.14 | 4 | 7 (0.967) | 8 (0.967) | 7 (0.967); 4–6 give 1.105 | 6 |
| 1000 | 0.1261 | 4.64 | 4 | 7 (0.973) | 8 (0.973) | 7 (0.973) | 7 |
| 3000 | 0.0729 | 5.43 | 5 | 8 (1.009) | 9 (1.009) | 7 (1.009) | 8 |
| 10⁴ | 0.0400 | 6.30 | 6 | 9 (1.074) | 10 (0.997) | 8 (0.921) | 9 |

(n = 3000 and 10⁴ are **extrapolated**: the ρ values are exact arithmetic, the claim that calls stay within
the stated band is not measured beyond n = 2000.)

**If violated.** `b < b_c`: the rotation rounds to the identity, `p_flip` sits at the 1e-9 clamp and the
search makes no progress (measured at every n: final gap ≥ 99.9 %, 0 % of workers reach any target, the
budget is burnt in ever larger Grover rounds). `b_c ≤ b < b_min`: the search works but with whatever radius the grid phase gives — e.g. n = 1000,
b = 4 has ρ = 1.56 (radius ×2.4) and hard-target reach falls from 92 % to 49 %; n = 200, b = 3 has ρ = 1.41
and calls are ×1.56. It can also be harmless by luck (n = 100, b = 3: ρ = 1.014).

**Better than more bits: choose the grid, then use the quantised angle.** The solver run already samples
with `θ_q`, so its oracle count is *exact* for a circuit that rotates by `θ_q`; the only "error" is a known,
different radius — and `bias = n/4` is a default, not a tuned optimum (at n ≥ 1000, M = 2000 a *larger*
radius is faster: ρ = 1.2 needs 0.84× / 0.77× the calls at n = 1000 / 2000). So a coarser grid that lands
near θ is fine, **provided all three hold**:

1. the solver is run on the same grid the circuit is costed with: `angle_precision_eps = π/2^(b+1)` for the
   integer `b` handed to the QEC tool. Today the pipeline simulates spacing `0.30·θ` (ρ = 0.90, the
   0.0079 → 0.0064 shift) but costs `⌈·⌉ = 6` bits, whose dyadic grid gives ρ = 1.105 at n = 500 — two
   different circuits, about 20 % apart in radius on opposite sides of θ;
2. the circuit emits the **quantised** angles `θ_q = (π/2^b)·round(θ·2^b/π)` and `π − θ_q`
   (`gen_knapsack.py` currently emits the exact doubles). A dyadic grid keeps `π − θ_q` on-grid, which the
   solver's model assumes (one flip probability for both incumbent bit values); a non-dyadic spacing does not;
3. `A` and `A†` are the same synthesised circuit (a0w §1a assumption (b); not tested here).

With that, the pipeline's present bit counts are adequate at n = 1000, 3000, 10⁴ (they equal `b_min`) and
one bit short of `b_min` at n = 100, 500; the last column but one of the table lists the smallest grid whose
actual landing point is within 10 % of θ.

## 1. Analytic — the rounding rule and where the cliff sits

`branch_quantize_angle` (`cbqs/src/Branching.h`, systematic mode) computes `θ = 2·asin(√p)`,
`θ_q = 2ε·round(θ/2ε)` (C `round`, half away from zero), `value_q = clamp(1 − sin²(θ_q/2))`. It is applied to
every phase and to every variable (all share one θ under a scalar bias), so the error is coherent.

- **Cliff.** `θ_q = 0 ⇔ θ/2ε < ½ ⇔ ε > θ` (at `ε = θ` exactly the tie rounds up to `2θ`). On a dyadic grid:
  `π/2^(b+1) > θ ⇔ b < log₂(π/θ) − 1`, hence `b_c = ⌈log₂(π/θ) − 1⌉`.
- **Error as a function of x = ε/θ.** `ρ(x) = 2x·round(1/(2x))`: for `1/(2k+1) < x ≤ 1/(2k−1)`, `ρ = 2kx ∈
  (2k/(2k+1), 2k/(2k−1)]`. So `|ρ − 1| ≤ x` always, the bound is attained at `x = 1/(2k−1)` (over-rotation,
  `ρ = 1 + x`) and approached at `x → 1/(2k+1)⁺` (under-rotation, `ρ → 1 − x`), and the error is exactly 0 at
  `x = 1/(2k)`. The single-step band `1/3 < x ≤ 1` is the wild one: `ρ = 2x ∈ (0.67, 2]`.
- **Flip probability / radius.** `p_q/p = sin²(ρθ/2)/sin²(θ/2) = ρ²·(1 − (ρ²−1)θ²/12 + …)`; the correction is
  below 4 % for n ≥ 100, ρ ≤ 2. Worst case for `ε ≤ c·θ`, `c ≤ 1/3`: `p_q/p ∈ [(1−c)², (1+c)²]`, i.e. a
  relative radius error of about `±2c`.
- **The pipeline's point.** `ε = 0.30·θ/2` is `x = 0.15`: `round(3.33) = 3`, `ρ = 0.90`, `p_q/p = 0.81` —
  the observed 0.0079 → 0.0064. The worst case inside `x ≤ 0.15` is `ρ ∈ [0.85, 1.15]`, `p_q/p ∈ [0.72, 1.32]`.
- **Dyadic grid.** With `u = θ·2^b/π`: `ρ = round(u)/u`, `|ρ − 1| ≤ 1/(2u)`. At `b_c`, `u ∈ [½, 1)`; at
  `b_c + k`, `u ∈ [2^(k−1), 2^k)` so `|ρ − 1| ≤ 2^(−k)`. That is where `b_c + 3 ⇒ 12.5 %` and
  `b_c + 4 ⇒ 6.25 %` come from. Consecutive bit counts often share a grid point (n = 500: 4, 5 and 6 bits
  all give `θ_q = π/16`).

All of this is mirrored in the driver (`quantise`, `b_collapse`) and asserted by its `selfcheck`.

## 2. Measurement

Per (n, arm): `instances × seeds` cells, 12 workers each; cold start; `M = 2000`; `stopping_time = 60` s
(never binding on a live arm — the tables print the count of live solves ended by the wall, 0 everywhere;
collapsed arms do run into it). Arms: `exact`; `exact2` (exact angles, seeds shifted by 1000 — the noise
control); `x<c>` (`ε = c·θ` on the solver's own grid; chosen to realise ρ = 0.68, 0.8, 0.9, 0.95, 1.0, 1.05,
1.1, 1.2, 1.3, 1.6, 1.9, 1.98, 0); `b±k` (dyadic grid at `b_c + k`).

Metric: per worker, oracle calls until its incumbent reaches a fixed target, censored at `M + 1`. Two
targets per instance, both taken from **disjoint calibration seeds** (101–104) of the exact arm so the exact
arm does not choose its own target: *easy* = what the median worker holds at `M/2`; *hard* = the 10th
percentile of worker finals at `M`. Per cell: the median over its 12 workers; arms are compared to `exact`
on the same (instance, seed) cells — median ratio with a bootstrap 95 % CI, and a Wilcoxon signed-rank p.
The hard target sits at the budget edge, so its ratio saturates at the censoring value (≈ 1.04–1.12 for
n ≥ 500); there the **reach %** column is the informative one.

**Calls-to-target ratio vs exact, by ρ: easy target / hard target (hard-target reach %)**
| theta_q/theta | p_q/p | n=100 cold | n=200 cold | n=500 cold | n=500 warm | n=1000 cold | n=2000 cold |
|---|---|---|---|---|---|---|---|
| 0.000 | 0.00 | 4.60 / 4.60 (0%) | 2.12 / 1.44 (0%) | 2.02 / 1.11 (0%) | - | 1.98 / 1.09 (0%) | 1.96 / 1.07 (0%) |
| 0.680 | 0.46 | 0.99 / 0.99 (99%) | 0.95 / 0.95 (89%) | 1.26 / 1.06 (77%) | 1.22 / 1.20 (100%) | 1.49 / 1.08 (0%) | 1.69 / 1.04 (0%) |
| 0.800 | 0.64 | 0.96 / 0.96 (98%) | 0.93 / 0.86 (98%) | 1.11 / 0.98 (86%) | - | 1.25 / 1.07 (9%) | 1.37 / 1.04 (0%) |
| 0.900 | 0.81 | 0.99 / 0.99 (98%) | 0.94 / 1.00 (91%) | 1.04 / 0.98 (92%) | 1.01 / 0.88 (100%) | 1.12 / 1.06 (64%) | 1.16 / 1.04 (7%) |
| 0.950 | 0.90 | 0.99 / 0.99 (96%) | 1.00 / 1.05 (95%) | 1.00 / 0.98 (90%) | - | 1.06 / 1.02 (77%) | 1.08 / 1.04 (43%) |
| 1.000 (noise control) | 1.00 | 1.10 / 1.10 (98%) | 0.96 / 1.04 (84%) | 0.98 / 0.99 (91%) | 1.04 / 0.90 (100%) | 0.99 / 1.00 (93%) | 1.00 / 1.00 (87%) |
| 1.050 | 1.10 | 1.01 / 1.01 (96%) | 0.99 / 1.07 (84%) | 0.98 / 1.03 (80%) | - | 0.95 / 0.98 (94%) | 0.93 / 0.95 (99%) |
| 1.100 | 1.21 | 1.11 / 1.11 (97%) | 1.07 / 1.09 (84%) | 0.99 / 1.04 (75%) | - | 0.92 / 0.97 (96%) | 0.87 / 0.91 (100%) |
| 1.200 | 1.44 | 1.22 / 1.22 (97%) | 1.21 / 1.13 (80%) | 0.97 / 1.11 (52%) | - | 0.84 / 0.97 (97%) | 0.77 / 0.84 (100%) |
| 1.300 | 1.69 | 1.53 / 1.53 (93%) | 1.40 / 1.35 (66%) | 0.98 / 1.12 (18%) | 1.35 / 1.32 (99%) | 0.79 / 0.97 (94%) | 0.69 / 0.78 (100%) |
| 1.600 | 2.56 | - | - | 1.20 / 1.12 (0%) | - | 0.67 / 1.07 (38%) | - |
| 1.900 | 3.61 | 3.34 / 3.34 (14%) | 2.07 / 1.51 (0%) | 1.69 / 1.12 (0%) | 4.49 / 5.00 (35%) | 0.62 / 1.08 (1%) | 0.39 / 0.60 (100%) |
| 1.980 | 3.92 | - | - | 1.88 / 1.12 (0%) | - | 0.61 / 1.08 (0%) | - |

Cells: n = 100 and 200: 2 instances × 4 seeds (8); n = 500, 1000, 2000: 4 × 8 (32), except the ρ = 0.8,
0.95, 1.05, 1.1 fill-in arms at n = 500 and 1000 (2 × 8 = 16) and the collapsed arms (1 × 2). The noise
control sets the resolution: ±2–3 % at n ≥ 500, about ±10 % at n = 100 and 200.

What the table says:

- **The cliff is exactly where the source puts it.** `x = 1.01` gives realised radius 0.00 and 0 % reach at
  all five n (as does `b_c − 1` at n = 500 and 1000); `x = 0.99` (ρ = 1.98) still searches.
- **No plateau.** At n ≥ 500 every arm with `|ρ − 1| ≥ 0.05` differs from exact beyond the noise control on
  at least one target (Wilcoxon p < 0.02), with one exception: ρ = 0.95 at n = 500 (p = 0.98 / 0.18).
- **The sign depends on the search stage.** At n = 100 and 200 the workers reach the optimum inside
  M (final gap 0.00 %); there under-rotation down to ρ = 0.68 is free and over-rotation costs
  (ρ = 1.2: +21–22 %; ρ = 1.3: +40–53 %; ρ = 1.9: ×2–3.3 and the optimum is mostly missed). At n = 1000 and
  2000 the budget ends 3 % and 14 % short of the optimum; there a larger radius is uniformly faster
  (n = 2000: calls ∝ roughly ρ^−1.5, ρ = 1.9 needs 0.39×) and under-rotation costs (ρ = 0.9: +12 % and
  +16 %, hard-target reach 92 → 64 % and 87 → 7 %). n = 500 sits in between: both directions cost on one of
  the two targets (ρ = 0.9: +3.6 % easy; ρ = 1.1: +4 % hard, reach 88 → 75 %; ρ = 1.2: reach 52 %).
- **Size of the effect near θ.** At `|ρ − 1| = 0.05` the largest resolved shift is 8 % (n = 2000, ρ = 0.95,
  easy target); at `|ρ − 1| = 0.10` it is 16 % (n = 2000, ρ = 0.9). (n = 100 and 200 show 7–11 % at these ρ,
  inside their ±10 % noise control.) The slope `|Δcalls/calls| / |ρ − 1|` is at
  most 1.6 in every cell, and grows with n at fixed M (0.4 → 1.2 → 1.6 for ρ = 0.9 at n = 500 → 1000 → 2000).
  A slope of 2 — calls inversely proportional to the radius — is the natural ceiling of the early-stage
  regime; the "±20 %" and "±10 %" in §0 are `1.6·c`.
- **The dyadic arms agree with the x-arms at equal ρ** (n = 2000: `b_c` has ρ = 1.099 and reproduces the
  ρ = 1.10 x-arm; n = 500: 4, 5 and 6 bits are the same grid point and give identical records), so ρ alone
  carries the effect, not the grid spacing.

## 3. Cold vs warm start (n = 500)

Warm = `m.general_greedy()` before `solve()`. On these ratio-sorted instances the greedy start is already
within 1–5 profit units of the DP optimum (20683 vs 20688; the targets are greedy + 1 and + 2), so the warm
search is pure near-optimum refinement: a handful of rare improvements per worker, heavy-tailed. Each solve
then spends most of its 2000 calls in large Grover rounds (30–90 s each on the loaded box), so only
2 instances × 4 seeds × 6 arms were run, with `stopping_time = 900` so that M and not the wall ends every
solve (0 wall-capped). With 8 cells the paired cell statistic resolves nothing below about ×1.5 (noise
control CI [0.69, 2.55]); pooling the 96 workers per arm (each normalised by its instance's exact-arm
median, Mann–Whitney against the exact arm's workers) does better:

| arm | ρ | hard target: median calls / exact | p | easy target: median | p | workers ending at the optimum |
|---|---|---|---|---|---|---|
| exact | 1.00 | 1.00 | – | 1.00 | – | 34 % |
| exact2 (noise control) | 1.00 | 0.96 | 0.68 | 1.10 | 0.35 | 41 % |
| x0.15 | 0.90 | 0.94 | 0.43 | 0.83 | 0.32 | 35 % |
| x0.34 | 0.68 | 1.20 | 0.023 | 1.20 | 0.063 | 31 % |
| x0.65 | 1.30 | 1.46 | 1.4e-05 | 1.36 | 0.0078 | 40 % |
| x0.95 | 1.90 | 4.04 | 5e-31 | 4.04 | 8e-22 | 5 % |

**The warm start does not change the recommendation.** It behaves like the cold runs that reach the optimum
(n = 100, 200): over-rotation costs (ρ = 1.3: +36–46 %, the same slope ≈ 1.5 as cold; ρ = 1.9: ×4 and the
optimum is mostly missed), under-rotation is cheap (ρ = 0.9: no detectable change; ρ = 0.68: about +20 %,
borderline). The pipeline's ρ = 0.90 point is indistinguishable from exact here too. **Null / limit:** the
warm data cannot resolve effects below roughly ±20 %, so whether warm is *more* sensitive than cold inside
`|ρ − 1| ≤ 0.1` is not established; nothing in the large-ρ arms suggests it is.

## 4. Reconciliation

- **a0w's "≈ 3 bits".** a0w ran Eq.29 instances at n = 60–150 with `opt_branching_radius = 2`
  (`θ = 2·asin(√(2/n))`; here `bias = n/4` gives radius ≈ 4, θ larger by ≈ √2), `opt_sat` radius 8, warm
  start, 4 workers, `M = T(n) ≈ 300`, and scored the **best-of-portfolio objective at a common budget**
  against a 0.1–0.16 % seed-noise floor on a factor-2 ε grid. Its `b*` is the coarsest grid not rejected on
  that metric, and it accepted ε = 0.25 at n = 60/90, i.e. `x = 0.68/0.84`, ρ = 1.36/1.67. So a0w's number
  **is the cliff** (`log₂(π/2θ)`, the same quantity as `b_c` here up to rounding): in a0w's convention the
  cliff is at 2.0 bits for n = 100 and 3.1 / 3.6 bits for n = 500 / 1000 with this bias. The present data
  agree with a0w on its own metric — at n = 100 and 200 every arm up to ρ = 1.3 ends at 0.00 % gap — and
  show what that metric hides: those same arms need 20–50 % more oracle calls to get there. a0w §6d already
  recorded that precision moves the oracle count; it did not price it.
- **The pipeline's "flat from exact to 5 bits at n = 500".** Consistent, not contradictory. (i) On the
  dyadic grid 4, 5 and 6 bits are the *same* angle at n = 500 (ρ = 1.105), and 7 bits is ρ = 0.967. (ii) In
  `real.py`'s parametrisation (`ε = eps_x·θ/2`) "5 bits" is `x ∈ [0.28, 0.55)`, where ρ wanders
  non-monotonically in (0.67, 1.2]. (iii) At n = 500 the effects for ρ ∈ [0.9, 1.1] are ≤ 4 % of the calls,
  and 4 seeds resolve roughly ±8 % (32 cells here resolve ±2–3 %). Which `eps_x` values that sweep used was
  not checked; had it landed on ρ = 1.2–1.3 the calls to a mid-run target would still look flat (0.97–0.98)
  while the reach of a near-final target drops to 52 % and 18 %. n = 500 at M = 2000 happens to be the size
  at which `bias = n/4` is closest to the best radius, which is why it looks flattest there.

## 5. What is measured, analytic, extrapolated

- **Analytic (exact):** the cliff `ε = θ` / `b_c(n)`; `ρ(x)`, the dyadic `ρ(n, b)` and the envelopes
  `|ρ − 1| ≤ c`, `≤ 2^(−k)`; `p_q/p ≈ ρ²`. The cliff is also measured at n = 100–2000.
- **Measured:** the dose–response of oracle calls in ρ for n ∈ {100, 200, 500, 1000, 2000}, cold,
  M = 2000, 12 workers, this knapsack family only; warm at n = 500 with few cells (§3).
- **Extrapolated:** everything at n = 3000 and 10⁴ except the ρ arithmetic. The risk is the slope: it grew
  with n at fixed M and is assumed to stay below 2. If M is scaled up with n so the search reaches the
  near-optimum stage, the n ≤ 200 picture (over-rotation costs, under-rotation free) is the relevant one.
- **Not tested:** other budgets M; other instance families or densities; the dithered (per-variable)
  synthesis model; independently synthesised `A`/`A†`; whether the QEC tool's `QEC_PRECISION = b` really
  means a dyadic `π/2^b` grid (assumed); the T-count trade (an extra bit is ≈ 3 T per rotation — compare it
  against a ≈ 10 % change in oracle calls using the pipeline's own inventory).
- Radius column = realised opt-phase Hamming radius from `result.branch_diagnostics`; it tracks `ρ²` as
  predicted (n = 500: 3.38 exact, 2.70 at ρ = 0.9, 5.00 at ρ = 1.2, 14.2 at ρ = 1.98).

## 6. Reproduce

```bash
python benchmarks/run_alr_precision_vs_n.py selfcheck
python benchmarks/run_alr_precision_vs_n.py run --n 500  --instances 4 --seeds 8
python benchmarks/run_alr_precision_vs_n.py run --n 1000 --instances 4 --seeds 8
python benchmarks/run_alr_precision_vs_n.py run --n 2000 --instances 4 --seeds 8 --arms exact,exact2,x0.15,x0.34,x0.4,x0.475,x0.525,x0.55,x0.3,x0.65,x0.95,b+0,b+1
python benchmarks/run_alr_precision_vs_n.py run --n 2000 --instances 2 --seeds 4 --arms x1.01
python benchmarks/run_alr_precision_vs_n.py run --n 200  --instances 2 --seeds 4 --arms exact,exact2,x0.15,x0.34,x0.4,x0.475,x0.525,x0.55,x0.3,x0.65,x0.95,b+0,b+1,x1.01
python benchmarks/run_alr_precision_vs_n.py run --n 100  --instances 2 --seeds 4 --arms exact,exact2,x0.15,x0.34,x0.4,x0.475,x0.525,x0.55,x0.3,x0.65,x0.95,b+0,b+1,x1.01
python benchmarks/run_alr_precision_vs_n.py run --n 500 --mode warm --wall 900 --instances 2 --seeds 4 --arms exact,exact2,x0.15,x0.34,x0.65,x0.95
python benchmarks/run_alr_precision_vs_n.py report
```

Runs resume (finished (arm, instance, seed) cells are skipped), which is how the ρ = 0.8/0.95/1.05/1.1
fill-in arms were added at n = 500 and 1000 with `--instances 2`. The `(value, oracle)` streams are
seed-deterministic, so the tables do not depend on machine load; the box was heavily loaded during these runs.

## Appendix — full per-n tables (`report` output)

Columns: `theta_q/theta` = ρ; `radius` = realised opt-phase Hamming radius; `first-of-12` = calls of the
first of the 12 workers to reach the easy target (the pipeline's 12-machine reading); gaps are to the exact
DP optimum, at M.

### n = 1000 cold M=2000  theta=0.1261  p_exact=0.00397  b_c=4  (live solves ended by the wall cap: 0)

| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 0.000 | - | 1.000 | 1.00 | 3.72 | 32 | 100% | 1002 | 1.000 [1.000, 1.000] | - | 92% | 1.000 [1.000, 1.000] | - | 906 | 3.05 | 3.88 |
| exact2 | 0.000 | - | 1.000 | 1.00 | 3.72 | 32 | 100% | 994 | 0.992 [0.988, 1.002] | 0.175 | 93% | 1.001 [0.991, 1.014] | 0.739 | 901 | 3.01 | 3.85 |
| x0.15 | 0.150 | 6.38 | 0.900 | 0.81 | 3.04 | 32 | 100% | 1123 | 1.117 [1.105, 1.129] | 7.95e-07 | 64% | 1.057 [1.050, 1.062] | 8.74e-07 | 1016 | 3.41 | 4.47 |
| x0.3 | 0.300 | 5.38 | 1.200 | 1.44 | 5.31 | 32 | 100% | 848 | 0.844 [0.841, 0.849] | 7.94e-07 | 97% | 0.965 [0.948, 0.978] | 4.41e-06 | 764 | 2.95 | 3.71 |
| x0.34 | 0.340 | 5.2 | 0.680 | 0.46 | 1.81 | 32 | 100% | 1492 | 1.491 [1.476, 1.497] | 7.95e-07 | 0% | 1.077 [1.068, 1.093] | 7.94e-07 | 1380 | 6.54 | 7.89 |
| x0.5 | 0.500 | 4.64 | 1.000 | 1.00 | 3.72 | 32 | 100% | 1002 | 1.000 [1.000, 1.000] | - | 92% | 1.000 [1.000, 1.000] | - | 906 | 3.05 | 3.88 |
| x0.65 | 0.650 | 4.26 | 1.300 | 1.69 | 6.22 | 32 | 100% | 787 | 0.787 [0.776, 0.803] | 7.94e-07 | 94% | 0.968 [0.950, 0.987] | 4.22e-05 | 701 | 3.18 | 3.77 |
| x0.8 | 0.800 | 3.96 | 1.600 | 2.55 | 9.44 | 32 | 100% | 669 | 0.666 [0.658, 0.678] | 4.66e-10 | 38% | 1.074 [1.067, 1.085] | 8.74e-07 | 592 | 4.13 | 4.86 |
| x0.95 | 0.950 | 3.71 | 1.900 | 3.60 | 13.35 | 32 | 100% | 620 | 0.621 [0.613, 0.625] | 7.94e-07 | 1% | 1.077 [1.068, 1.093] | 7.94e-07 | 515 | 5.41 | 6.20 |
| x0.99 | 0.990 | 3.65 | 1.980 | 3.91 | 14.52 | 32 | 100% | 609 | 0.607 [0.601, 0.623] | 7.94e-07 | 0% | 1.077 [1.068, 1.093] | 7.94e-07 | 520 | 5.72 | 6.56 |
| x1.01 | 1.010 | 3.62 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 1.979 [1.977, 1.981] | - | 0% | 1.092 [1.079, 1.105] | - | 2001 | 100.00 | 100.00 |
| b-1 | 1.557 | 3 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 1.979 [1.977, 1.981] | - | 0% | 1.092 [1.079, 1.105] | - | 2001 | 100.00 | 100.00 |
| b+0 | 0.779 | 4 | 1.557 | 2.42 | 8.94 | 32 | 100% | 692 | 0.692 [0.684, 0.697] | 7.94e-07 | 49% | 1.065 [1.055, 1.076] | 2.23e-06 | 607 | 4.09 | 4.71 |
| b+1 | 0.389 | 5 | 0.779 | 0.61 | 2.32 | 32 | 100% | 1290 | 1.290 [1.276, 1.299] | 7.94e-07 | 9% | 1.077 [1.068, 1.093] | 7.94e-07 | 1184 | 4.55 | 5.73 |
| b+2 | 0.195 | 6 | 1.168 | 1.36 | 5.03 | 32 | 100% | 866 | 0.862 [0.856, 0.873] | 7.93e-07 | 97% | 0.955 [0.948, 0.971] | 3.53e-06 | 786 | 2.96 | 3.64 |
| x0.4 | 0.400 | 4.96 | 0.800 | 0.64 | 2.44 | 16 | 100% | 1245 | 1.249 [1.235, 1.263] | 0.000437 | 9% | 1.074 [1.062, 1.079] | 0.000437 | 1142 | 4.27 | 5.25 |
| x0.475 | 0.475 | 4.71 | 0.950 | 0.90 | 3.36 | 16 | 100% | 1046 | 1.058 [1.039, 1.063] | 3.05e-05 | 77% | 1.025 [1.017, 1.036] | 0.00112 | 952 | 3.05 | 4.10 |
| x0.525 | 0.525 | 4.57 | 1.050 | 1.10 | 4.08 | 16 | 100% | 944 | 0.953 [0.937, 0.967] | 0.000437 | 94% | 0.979 [0.970, 0.998] | 0.0335 | 866 | 2.80 | 3.66 |
| x0.55 | 0.550 | 4.5 | 1.100 | 1.21 | 4.47 | 16 | 100% | 901 | 0.916 [0.906, 0.925] | 0.000436 | 96% | 0.970 [0.955, 0.991] | 0.000763 | 812 | 2.85 | 3.64 |

### n = 100 cold M=2000  theta=0.3873  p_exact=0.03704  b_c=3  (live solves ended by the wall cap: 0)

| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 0.000 | - | 1.000 | 1.00 | 2.95 | 8 | 99% | 604 | 1.000 [1.000, 1.000] | - | 99% | 1.000 [1.000, 1.000] | - | 370 | 0.00 | 0.00 |
| exact2 | 0.000 | - | 1.000 | 1.00 | 2.95 | 8 | 98% | 628 | 1.100 [1.025, 1.162] | 0.0234 | 98% | 1.100 [1.025, 1.162] | 0.0234 | 344 | 0.00 | 0.00 |
| x0.15 | 0.150 | 4.76 | 0.900 | 0.81 | 2.33 | 8 | 98% | 559 | 0.990 [0.848, 1.070] | 0.641 | 98% | 0.990 [0.848, 1.070] | 0.641 | 310 | 0.00 | 0.00 |
| x0.34 | 0.340 | 3.58 | 0.680 | 0.47 | 1.24 | 8 | 99% | 602 | 0.993 [0.948, 1.153] | 1 | 99% | 0.993 [0.948, 1.153] | 1 | 338 | 0.00 | 0.00 |
| x0.4 | 0.400 | 3.34 | 0.800 | 0.64 | 1.78 | 8 | 98% | 531 | 0.956 [0.894, 1.009] | 0.25 | 98% | 0.956 [0.894, 1.009] | 0.25 | 320 | 0.00 | 0.00 |
| x0.475 | 0.475 | 3.09 | 0.950 | 0.90 | 2.63 | 8 | 96% | 530 | 0.990 [0.879, 1.047] | 0.312 | 96% | 0.990 [0.879, 1.047] | 0.312 | 316 | 0.00 | 0.00 |
| x0.525 | 0.525 | 2.95 | 1.050 | 1.10 | 3.28 | 8 | 96% | 556 | 1.007 [0.917, 1.158] | 0.812 | 96% | 1.007 [0.917, 1.158] | 0.812 | 345 | 0.00 | 0.00 |
| x0.55 | 0.550 | 2.88 | 1.100 | 1.21 | 3.64 | 8 | 97% | 613 | 1.109 [0.927, 1.180] | 0.195 | 97% | 1.109 [0.927, 1.180] | 0.195 | 346 | 0.00 | 0.00 |
| x0.3 | 0.300 | 3.76 | 1.200 | 1.43 | 4.41 | 8 | 97% | 659 | 1.219 [0.958, 1.325] | 0.0547 | 97% | 1.219 [1.061, 1.325] | 0.0547 | 401 | 0.00 | 0.00 |
| x0.65 | 0.650 | 2.64 | 1.300 | 1.68 | 5.25 | 8 | 93% | 892 | 1.534 [1.290, 1.693] | 0.00781 | 93% | 1.534 [1.319, 1.693] | 0.00781 | 479 | 0.00 | 0.00 |
| x0.95 | 0.950 | 2.09 | 1.900 | 3.49 | 11.71 | 8 | 14% | 2001 | 3.339 [2.943, 4.532] | 0.00781 | 14% | 3.339 [2.943, 4.532] | 0.00781 | 1662 | 0.00 | 0.31 |
| b+0 | 0.507 | 3 | 1.014 | 1.03 | 3.04 | 8 | 100% | 588 | 1.005 [0.946, 1.113] | 0.844 | 100% | 1.005 [0.946, 1.113] | 0.844 | 354 | 0.00 | 0.00 |
| b+1 | 0.253 | 4 | 1.014 | 1.03 | 3.04 | 8 | 100% | 588 | 1.005 [0.946, 1.113] | 0.844 | 100% | 1.005 [0.946, 1.113] | 0.844 | 354 | 0.00 | 0.00 |
| x1.01 | 1.010 | 2.01 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 4.596 [4.532, 4.659] | - | 0% | 4.596 [4.532, 4.659] | - | 2001 | 100.00 | 100.00 |

### n = 2000 cold M=2000  theta=0.0893  p_exact=0.00199  b_c=5  (live solves ended by the wall cap: 0)

| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 0.000 | - | 1.000 | 1.00 | 4.04 | 32 | 100% | 1008 | 1.000 [1.000, 1.000] | - | 87% | 1.000 [1.000, 1.000] | - | 930 | 13.89 | 14.99 |
| exact2 | 0.000 | - | 1.000 | 1.00 | 4.04 | 32 | 100% | 1006 | 1.003 [0.991, 1.016] | 0.765 | 87% | 1.001 [0.992, 1.008] | 0.926 | 938 | 13.81 | 15.15 |
| x0.15 | 0.150 | 6.87 | 0.900 | 0.81 | 3.31 | 32 | 100% | 1169 | 1.159 [1.151, 1.167] | 7.94e-07 | 7% | 1.044 [1.036, 1.057] | 4.66e-10 | 1077 | 16.00 | 17.84 |
| x0.34 | 0.340 | 5.69 | 0.680 | 0.46 | 1.90 | 32 | 100% | 1703 | 1.688 [1.672, 1.700] | 7.94e-07 | 0% | 1.044 [1.036, 1.058] | 4.66e-10 | 1614 | 26.23 | 28.22 |
| x0.4 | 0.400 | 5.46 | 0.800 | 0.64 | 2.64 | 32 | 100% | 1375 | 1.366 [1.356, 1.374] | 7.94e-07 | 0% | 1.044 [1.036, 1.058] | 4.66e-10 | 1292 | 19.80 | 21.69 |
| x0.475 | 0.475 | 5.21 | 0.950 | 0.90 | 3.67 | 32 | 100% | 1087 | 1.078 [1.073, 1.085] | 7.93e-07 | 43% | 1.043 [1.035, 1.055] | 4.66e-10 | 1016 | 14.96 | 16.43 |
| x0.525 | 0.525 | 5.07 | 1.050 | 1.10 | 4.42 | 32 | 100% | 943 | 0.934 [0.927, 0.945] | 7.92e-07 | 99% | 0.947 [0.945, 0.952] | 7.95e-07 | 876 | 12.78 | 14.23 |
| x0.55 | 0.550 | 5 | 1.100 | 1.21 | 4.82 | 32 | 100% | 877 | 0.868 [0.863, 0.877] | 7.95e-07 | 100% | 0.913 [0.902, 0.919] | 7.94e-07 | 823 | 12.00 | 13.37 |
| x0.3 | 0.300 | 5.87 | 1.200 | 1.44 | 5.67 | 32 | 100% | 774 | 0.769 [0.761, 0.778] | 7.94e-07 | 100% | 0.840 [0.831, 0.850] | 7.93e-07 | 715 | 10.95 | 12.05 |
| x0.65 | 0.650 | 4.76 | 1.300 | 1.69 | 6.60 | 32 | 100% | 691 | 0.687 [0.682, 0.690] | 7.93e-07 | 100% | 0.782 [0.775, 0.787] | 7.94e-07 | 636 | 10.33 | 11.41 |
| x0.95 | 0.950 | 4.21 | 1.900 | 3.60 | 13.74 | 32 | 100% | 390 | 0.387 [0.383, 0.391] | 7.94e-07 | 100% | 0.604 [0.595, 0.609] | 7.95e-07 | 347 | 9.97 | 10.84 |
| b+0 | 0.550 | 5 | 1.099 | 1.21 | 4.82 | 32 | 100% | 878 | 0.870 [0.864, 0.879] | 7.94e-07 | 100% | 0.911 [0.902, 0.918] | 7.94e-07 | 824 | 12.16 | 13.41 |
| b+1 | 0.275 | 6 | 1.099 | 1.21 | 4.82 | 32 | 100% | 878 | 0.870 [0.863, 0.879] | 7.94e-07 | 100% | 0.911 [0.902, 0.918] | 7.94e-07 | 824 | 12.16 | 13.41 |
| x1.01 | 1.010 | 4.12 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 1.963 [1.946, 1.980] | - | 0% | 1.069 [1.063, 1.075] | - | 2001 | 100.00 | 100.00 |

### n = 200 cold M=2000  theta=0.2782  p_exact=0.01923  b_c=3  (live solves ended by the wall cap: 0)

| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 0.000 | - | 1.000 | 1.00 | 3.11 | 8 | 100% | 964 | 1.000 [1.000, 1.000] | - | 88% | 1.000 [1.000, 1.000] | - | 722 | 0.00 | 0.00 |
| exact2 | 0.000 | - | 1.000 | 1.00 | 3.11 | 8 | 100% | 925 | 0.962 [0.903, 1.019] | 0.25 | 84% | 1.036 [0.901, 1.089] | 1 | 694 | 0.00 | 0.00 |
| x0.15 | 0.150 | 5.23 | 0.900 | 0.81 | 2.46 | 8 | 100% | 940 | 0.936 [0.909, 1.056] | 0.383 | 91% | 1.004 [0.939, 1.046] | 0.945 | 686 | 0.00 | 0.01 |
| x0.34 | 0.340 | 4.05 | 0.680 | 0.46 | 1.32 | 8 | 100% | 958 | 0.950 [0.906, 1.039] | 0.383 | 89% | 0.955 [0.845, 1.006] | 0.0547 | 736 | 0.00 | 0.00 |
| x0.4 | 0.400 | 3.82 | 0.800 | 0.64 | 1.89 | 8 | 100% | 878 | 0.926 [0.890, 0.988] | 0.0781 | 98% | 0.861 [0.736, 0.984] | 0.0547 | 668 | 0.00 | 0.00 |
| x0.475 | 0.475 | 3.57 | 0.950 | 0.90 | 2.78 | 8 | 100% | 952 | 1.003 [0.951, 1.027] | 0.742 | 95% | 1.054 [0.881, 1.168] | 0.742 | 724 | 0.00 | 0.01 |
| x0.525 | 0.525 | 3.43 | 1.050 | 1.10 | 3.47 | 8 | 100% | 937 | 0.992 [0.863, 1.108] | 0.641 | 84% | 1.070 [0.925, 1.120] | 0.461 | 698 | 0.00 | 0.01 |
| x0.55 | 0.550 | 3.36 | 1.100 | 1.21 | 3.85 | 8 | 100% | 1039 | 1.068 [0.953, 1.178] | 0.195 | 84% | 1.093 [0.985, 1.222] | 0.109 | 718 | 0.00 | 0.01 |
| x0.3 | 0.300 | 4.23 | 1.200 | 1.44 | 4.66 | 8 | 99% | 1207 | 1.213 [1.120, 1.363] | 0.00781 | 80% | 1.133 [1.083, 1.269] | 0.0156 | 866 | 0.00 | 0.01 |
| x0.65 | 0.650 | 3.12 | 1.300 | 1.68 | 5.56 | 8 | 98% | 1315 | 1.398 [1.152, 1.498] | 0.00781 | 66% | 1.352 [1.244, 1.493] | 0.00781 | 955 | 0.00 | 0.04 |
| x0.95 | 0.950 | 2.57 | 1.900 | 3.55 | 12.46 | 8 | 0% | 2001 | 2.075 [1.943, 2.174] | 0.00781 | 0% | 1.507 [1.423, 1.626] | 0.00781 | 2001 | 0.65 | 1.42 |
| b+0 | 0.706 | 3 | 1.411 | 1.98 | 6.64 | 8 | 91% | 1530 | 1.559 [1.471, 1.712] | 0.00781 | 38% | 1.507 [1.423, 1.588] | 0.00781 | 1092 | 0.00 | 0.12 |
| b+1 | 0.353 | 4 | 0.706 | 0.50 | 1.44 | 8 | 100% | 942 | 0.981 [0.932, 1.022] | 0.461 | 89% | 1.105 [0.973, 1.149] | 0.109 | 674 | 0.00 | 0.01 |
| x1.01 | 1.010 | 2.48 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 2.116 [2.068, 2.163] | - | 0% | 1.440 [1.423, 1.456] | - | 2001 | 100.00 | 100.00 |

### n = 500 cold M=2000  theta=0.1777  p_exact=0.00787  b_c=4  (live solves ended by the wall cap: 0)

| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 0.000 | - | 1.000 | 1.00 | 3.38 | 32 | 100% | 1015 | 1.000 [1.000, 1.000] | - | 88% | 1.000 [1.000, 1.000] | - | 892 | 0.17 | 0.40 |
| exact2 | 0.000 | - | 1.000 | 1.00 | 3.38 | 32 | 100% | 1009 | 0.982 [0.974, 1.012] | 0.14 | 91% | 0.995 [0.977, 1.013] | 0.64 | 882 | 0.15 | 0.39 |
| x0.15 | 0.150 | 5.88 | 0.900 | 0.81 | 2.70 | 32 | 100% | 1055 | 1.036 [1.009, 1.057] | 0.00023 | 92% | 0.980 [0.954, 1.006] | 0.0622 | 932 | 0.16 | 0.35 |
| x0.3 | 0.300 | 4.88 | 1.200 | 1.44 | 5.00 | 32 | 100% | 978 | 0.966 [0.946, 0.981] | 0.000198 | 52% | 1.106 [1.086, 1.124] | 4.66e-10 | 844 | 0.37 | 0.66 |
| x0.34 | 0.340 | 4.7 | 0.680 | 0.46 | 1.52 | 32 | 100% | 1266 | 1.258 [1.230, 1.274] | 7.94e-07 | 77% | 1.059 [1.050, 1.079] | 4.22e-06 | 1127 | 0.19 | 0.43 |
| x0.5 | 0.500 | 4.14 | 1.000 | 1.00 | 3.38 | 32 | 100% | 1015 | 1.000 [1.000, 1.000] | - | 88% | 1.000 [1.000, 1.000] | - | 892 | 0.17 | 0.40 |
| x0.65 | 0.650 | 3.77 | 1.300 | 1.69 | 5.92 | 32 | 100% | 1004 | 0.982 [0.971, 1.002] | 0.0267 | 18% | 1.122 [1.110, 1.155] | 4.66e-10 | 870 | 0.49 | 0.87 |
| x0.8 | 0.800 | 3.47 | 1.600 | 2.55 | 9.15 | 32 | 100% | 1228 | 1.199 [1.178, 1.231] | 7.95e-07 | 0% | 1.122 [1.108, 1.155] | 4.66e-10 | 1008 | 1.40 | 1.99 |
| x0.95 | 0.950 | 3.22 | 1.900 | 3.59 | 13.04 | 32 | 87% | 1725 | 1.689 [1.639, 1.769] | 7.94e-07 | 0% | 1.122 [1.110, 1.158] | 4.66e-10 | 1398 | 2.63 | 3.45 |
| x0.99 | 0.990 | 3.16 | 1.980 | 3.89 | 14.18 | 32 | 57% | 1964 | 1.882 [1.828, 1.947] | 7.95e-07 | 0% | 1.122 [1.110, 1.154] | 4.66e-10 | 1533 | 2.97 | 3.85 |
| x1.01 | 1.010 | 3.13 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 2.023 [2.022, 2.023] | - | 0% | 1.111 [1.103, 1.120] | - | 2001 | 99.95 | 100.00 |
| b-1 | 1.105 | 3 | 0.000 | 0.00 | 0.00 | 2 | 0% | 2001 | 2.023 [2.022, 2.023] | - | 0% | 1.111 [1.103, 1.120] | - | 2001 | 100.00 | 100.00 |
| b+0 | 0.552 | 4 | 1.105 | 1.22 | 4.19 | 32 | 100% | 998 | 0.992 [0.977, 1.001] | 0.0225 | 76% | 1.041 [1.024, 1.058] | 1.21e-05 | 884 | 0.25 | 0.52 |
| b+1 | 0.276 | 5 | 1.105 | 1.22 | 4.19 | 32 | 100% | 998 | 0.992 [0.979, 1.001] | 0.0225 | 76% | 1.041 [1.024, 1.058] | 1.21e-05 | 884 | 0.25 | 0.52 |
| b+2 | 0.138 | 6 | 1.105 | 1.22 | 4.19 | 32 | 100% | 998 | 0.992 [0.979, 1.001] | 0.0225 | 76% | 1.041 [1.024, 1.058] | 1.21e-05 | 884 | 0.25 | 0.52 |
| x0.4 | 0.400 | 4.47 | 0.800 | 0.64 | 2.10 | 16 | 100% | 1121 | 1.108 [1.081, 1.128] | 6.1e-05 | 86% | 0.980 [0.968, 1.029] | 0.365 | 1010 | 0.13 | 0.36 |
| x0.475 | 0.475 | 4.22 | 0.950 | 0.90 | 3.01 | 16 | 100% | 1019 | 1.000 [0.985, 1.016] | 0.979 | 90% | 0.980 [0.957, 1.011] | 0.179 | 902 | 0.17 | 0.38 |
| x0.525 | 0.525 | 4.07 | 1.050 | 1.10 | 3.75 | 16 | 100% | 996 | 0.981 [0.965, 0.992] | 0.0182 | 80% | 1.028 [1.008, 1.047] | 0.00716 | 862 | 0.24 | 0.45 |
| x0.55 | 0.550 | 4.01 | 1.100 | 1.21 | 4.14 | 16 | 100% | 1004 | 0.988 [0.969, 1.010] | 0.205 | 75% | 1.038 [1.023, 1.073] | 0.00565 | 890 | 0.29 | 0.50 |

### n = 500 warm M=2000  theta=0.1777  p_exact=0.00787  b_c=4  (live solves ended by the wall cap: 0)

| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| exact | 0.000 | - | 1.000 | 1.00 | 3.16 | 8 | 91% | 446 | 1.000 [1.000, 1.000] | - | 100% | 1.000 [1.000, 1.000] | - | 158 | 0.00 | 0.01 |
| exact2 | 0.000 | - | 1.000 | 1.00 | 3.17 | 8 | 84% | 468 | 1.038 [0.690, 2.553] | 0.641 | 100% | 0.897 [0.696, 1.168] | 0.461 | 142 | 0.00 | 0.01 |
| x0.15 | 0.150 | 5.88 | 0.900 | 0.81 | 2.50 | 8 | 92% | 415 | 1.008 [0.595, 1.287] | 0.945 | 100% | 0.881 [0.756, 1.080] | 0.195 | 153 | 0.00 | 0.01 |
| x0.34 | 0.340 | 4.7 | 0.680 | 0.46 | 1.33 | 8 | 85% | 558 | 1.215 [0.825, 1.554] | 0.375 | 100% | 1.203 [0.825, 1.554] | 0.375 | 218 | 0.00 | 0.01 |
| x0.65 | 0.650 | 3.77 | 1.300 | 1.69 | 5.66 | 8 | 93% | 507 | 1.351 [1.112, 1.614] | 0.00781 | 99% | 1.322 [1.178, 1.614] | 0.00781 | 254 | 0.00 | 0.01 |
| x0.95 | 0.950 | 3.22 | 1.900 | 3.59 | 12.77 | 8 | 25% | 2001 | 4.492 [3.114, 5.308] | 0.00781 | 35% | 4.996 [3.114, 6.615] | 0.00781 | 1042 | 0.00 | 0.01 |

pooled workers (calls / instance's exact-arm median; censored at M+1):

| arm | theta_q/theta | workers | hard target: median | p (MWU) | easy target: median | p (MWU) | workers ending at OPT |
|---|---|---|---|---|---|---|---|
| exact | 1.000 | 96 | 1.00 | - | 1.00 | - | 34% |
| exact2 | 1.000 | 96 | 0.96 | 0.678 | 1.10 | 0.347 | 41% |
| x0.15 | 0.900 | 96 | 0.94 | 0.426 | 0.83 | 0.322 | 35% |
| x0.34 | 0.680 | 96 | 1.20 | 0.0228 | 1.20 | 0.0625 | 31% |
| x0.65 | 1.300 | 96 | 1.46 | 1.41e-05 | 1.36 | 0.00783 | 40% |
| x0.95 | 1.900 | 96 | 4.04 | 4.62e-31 | 4.04 | 7.54e-22 | 5% |
