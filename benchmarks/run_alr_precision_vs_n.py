"""bd alr -- smallest safe angle precision as a function of n (knapsack, bias = n/4).

Probe driver for benchmarks/ANGLE_PRECISION_VS_N_FINDINGS.md. Mirrors the external FT cost
pipeline's CBQS call (pipeline/run.py::cbqs_run, repro/handover/cbqs/real.py): knapsack
instances (profit/weight uniform 1..100, ratio-sorted, capacity = sum(w)//2), bias = n/4,
12 workers, M = 2000, wall cap set on every solve (CLAUDE.md RUN POLICY).

Arms are angle grids, named by what fixes them:
  exact      -- lever off                      exact2 -- lever off, seeds shifted (noise control)
  x<c>       -- solver grid eps = c*theta      (theta_q = 2*eps*round(theta/(2*eps)), Branching.h)
  b<k>       -- k-bit dyadic grid, spacing pi/2^k, i.e. eps = pi/2^(k+1), k relative to the
                collapse threshold b_c(n) = ceil(log2(pi/theta) - 1): b-1 (collapsed), b+0, b+1, b+2

  python benchmarks/run_alr_precision_vs_n.py run --n 500 [--mode warm] [--M 2000]
  python benchmarks/run_alr_precision_vs_n.py report
  python benchmarks/run_alr_precision_vs_n.py selfcheck
"""
import argparse, glob, json, math, os, random, statistics, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "benchmarks", "alr_precision_vs_n")
X_ARMS = (0.15, 0.30, 0.34, 0.5, 0.65, 0.8, 0.95, 0.99, 1.01)
X_ARMS += (0.4, 0.475, 0.525, 0.55)             # fill in theta_q/theta = 0.8, 0.95, 1.05, 1.1 (single grid step, rho = 2x)
CHECKPOINTS = (0.125, 0.25, 0.5, 0.75, 1.0)          # fractions of M at which the incumbent is read
CAL_SEEDS = (101, 102, 103, 104)                     # disjoint from the evaluation seeds


def theta_of(n):
    return 2 * math.asin(math.sqrt(1 / (n / 4 + 2)))


def quantise(theta, eps):
    """Mirror of branch_quantize_angle (systematic): C round() is half-away-from-zero."""
    return 2 * eps * math.floor(theta / (2 * eps) + 0.5)


def b_collapse(n):
    """Smallest dyadic bit count whose grid (spacing pi/2^b) does not round theta to 0."""
    return math.ceil(math.log2(math.pi / theta_of(n)) - 1)


def arms_for(n):
    th, bc = theta_of(n), b_collapse(n)
    arms = {"exact": None, "exact2": None}
    arms.update({f"x{c}": c * th for c in X_ARMS})
    arms.update({f"b{d:+d}": math.pi / 2 ** (bc + d + 1) for d in (-1, 0, 1, 2)})
    return arms


def instance(n, seed, rng=100):                      # == pipeline/run.py::instance
    r = random.Random(seed)
    items = [(r.randint(1, rng), r.randint(1, rng)) for _ in range(n)]
    items.sort(key=lambda pw: pw[1] / pw[0])
    p, w = [a for a, _ in items], [b for _, b in items]
    return p, w, sum(w) // 2


def knapsack_opt(p, w, cap):
    import numpy as np
    best = np.zeros(cap + 1, dtype=np.int64)
    for pi, wi in zip(p, w):
        best[wi:] = np.maximum(best[wi:], best[:-wi] + pi)
    return int(best[cap])


def solve(n, inst, seed, eps, mode, M, wall, workers=12):
    import cbqs
    assert cbqs.__file__.startswith(ROOT), f"wrong checkout imported: {cbqs.__file__}"
    from cbqs import Model, MAXIMIZE
    p, w, cap = inst
    m = Model(); x = m.add_variables(n)
    m.add_constraint(sum(x[i] * w[i] for i in range(n)) <= cap)
    m.set_objective(sum(x[i] * p[i] for i in range(n)), MAXIMIZE)
    m.close()
    start = 0
    if mode == "warm":
        gv, gf = m.general_greedy()
        assert gf, "greedy start infeasible on a knapsack"
        start = gv
    m.seed = seed
    for k, v in (("M", M), ("num_workers", workers), ("stopping_time", wall), ("branching_bias", n / 4)):
        m.set_param(k, v)
    if eps:
        m.set_param("angle_precision_eps", eps)
    t = time.time(); r = m.solve(); el = time.time() - t
    # every worker holds the start value (0 cold / greedy warm) at oracle 0; improvements only are logged
    streams = [[(start, 0)] + [(v, o) for v, o, *_ in h] for h in r.worker_histories]
    return streams, r.objective if r.objective is not None else start, el, (r.branch_diagnostics or {}).get("radius_mean"), r.oracle_calls


def reach(stream, target):
    return next((o for v, o in stream if v >= target), None)


def value_at(stream, oracle):
    return max(v for v, o in stream if o <= oracle)


def run(args):
    n, th = args.n, theta_of(args.n)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"n{n}_{args.mode}_M{args.M}.jsonl")
    done = set()
    if os.path.exists(path):
        done = {(d["arm"], d["inst"], d["seed"]) for d in map(json.loads, open(path)) if "arm" in d}
    out = open(path, "a")
    arms = arms_for(n)
    if args.arms:
        arms = {a: arms[a] for a in args.arms.split(",")}
    for inst_seed in range(1, args.instances + 1):
        inst = instance(n, inst_seed)
        opt = knapsack_opt(*inst)
        # targets from DISJOINT calibration seeds of the exact arm: the 10th / 50th percentile of
        # worker finals, so the exact arm is not favoured by having chosen its own target
        if ("cal", inst_seed, 0) not in done:
            cs = [s for c in CAL_SEEDS for s in solve(n, inst, c, None, args.mode, args.M, args.wall)[0]]
            finals = sorted(s[-1][0] for s in cs)
            cal = {"cal": True, "arm": "cal", "inst": inst_seed, "seed": 0, "opt": opt,
                   "t10": finals[len(finals) // 10], "t50": finals[len(finals) // 2],
                   # an easier, mostly uncensored target: what the median exact worker holds at M/2
                   "tH": statistics.median(value_at(s, args.M / 2) for s in cs)}
            out.write(json.dumps(cal) + "\n"); out.flush()
        else:
            cal = next(d for d in map(json.loads, open(path)) if d.get("cal") and d["inst"] == inst_seed)
        for arm, eps in arms.items():
            thq = quantise(th, eps) if eps else th
            collapsed = thq == 0
            # collapsed arms run to the wall cap and never move: fewer cells suffice
            if collapsed and inst_seed > 1:
                continue
            for seed in range(1, (min(args.seeds, 2) if collapsed else args.seeds) + 1):
                if (arm, inst_seed, seed) in done:
                    continue
                streams, obj, el, radius, calls = solve(n, inst, seed + (1000 if arm == "exact2" else 0), eps, args.mode, args.M, args.wall)
                rec = {"n": n, "mode": args.mode, "M": args.M, "arm": arm, "inst": inst_seed, "seed": seed,
                       "eps": eps, "x": eps / th if eps else 0, "rho": thq / th,
                       "p_exact": math.sin(th / 2) ** 2, "p_q": math.sin(thq / 2) ** 2,
                       "bits": math.log2(math.pi / (2 * eps)) if eps else None,
                       "obj": obj, "elapsed": round(el, 2), "radius": radius, "oracle_calls": calls,      # < M => the wall cap ended the solve
                      
                       "final": [s[-1][0] for s in streams], "oracles": [s[-1][1] for s in streams],
                       "reachH": [reach(s, cal["tH"]) for s in streams],
                       "reach10": [reach(s, cal["t10"]) for s in streams],
                       "reach50": [reach(s, cal["t50"]) for s in streams],
                       "at": [[value_at(s, c * args.M) for c in CHECKPOINTS] for s in streams]}
                out.write(json.dumps(rec) + "\n"); out.flush()
                print(f"n={n} {args.mode} inst={inst_seed} seed={seed} {arm:7s} rho={rec['rho']:.3f} obj={obj} "
                      f"gap={100 * (opt - obj) / opt:.2f}% radius={radius} {el:.1f}s", flush=True)


def report(args):
    from scipy.stats import wilcoxon
    rnd = random.Random(0)
    summary = []
    for path in sorted(glob.glob(os.path.join(OUT, "*.jsonl"))):
        recs = [json.loads(l) for l in open(path)]
        cal = {d["inst"]: d for d in recs if d.get("cal")}
        recs = [d for d in recs if not d.get("cal") and "reachH" in d]
        if not recs:
            continue
        n, mode, M = recs[0]["n"], recs[0]["mode"], recs[0]["M"]
        cens = M + 1                                  # a worker that never reaches the target is censored at M+1

        def cell(d):                                  # one (instance, seed) solve -> scalars
            c = {"gap": 100 * (cal[d["inst"]]["opt"] - max(d["final"])) / cal[d["inst"]]["opt"],
                 "gapmed": 100 * (cal[d["inst"]]["opt"] - statistics.median(d["final"])) / cal[d["inst"]]["opt"]}
            for t in ("H", "10"):
                r = [x if x is not None else cens for x in d["reach" + t]]
                c["med" + t], c["first" + t] = statistics.median(r), min(r)
                c["frac" + t] = sum(x is not None for x in d["reach" + t]) / len(r)
            return c
        by = {}
        for d in recs:
            by.setdefault(d["arm"], {})[(d["inst"], d["seed"])] = (d, cell(d))
        ex = by["exact"]
        wallcapped = sum(d["oracle_calls"] < M for d in recs if d["rho"] > 0)
        print(f"\n### n={n} {mode} M={M}  theta={theta_of(n):.4f}  p_exact={recs[0]['p_exact']:.5f}  b_c={b_collapse(n)}  "
              f"(live solves ended by the wall cap: {wallcapped})\n")
        print("| arm | eps/theta | bits | theta_q/theta | p_q/p | radius | cells | easy target: reach | calls | ratio vs exact [95% CI] | p | "
              "hard target: reach | ratio [95% CI] | p | first-of-12 (easy) | best gap % | median-worker gap % |")
        print("|" + "---|" * 17)
        for arm, cells in by.items():
            keys = sorted(set(cells) & set(ex))
            d0 = cells[keys[0]][0]
            a = [cells[k][1] for k in keys]; e = [ex[k][1] for k in keys]
            row = {"n": n, "mode": mode, "M": M, "arm": arm, "x": d0["x"], "bits": d0["bits"], "rho": d0["rho"],
                   "p_ratio": d0["p_q"] / d0["p_exact"], "cells": len(keys),
                   "radius": statistics.mean(c[0]["radius"] for c in cells.values() if c[0]["radius"] is not None),
                   "gap": statistics.median(x["gap"] for x in a), "gapmed": statistics.median(x["gapmed"] for x in a),
                   "max_elapsed": max(c[0]["elapsed"] for c in cells.values())}
            for t in ("H", "10"):
                ratios = [x["med" + t] / y["med" + t] for x, y in zip(a, e)]
                boot = sorted(statistics.median(rnd.choices(ratios, k=len(ratios))) for _ in range(2000))
                diffs = [x["med" + t] - y["med" + t] for x, y in zip(a, e)]
                row.update({"frac" + t: statistics.mean(x["frac" + t] for x in a), "calls" + t: statistics.median(x["med" + t] for x in a),
                            "first" + t: statistics.median(x["first" + t] for x in a), "ratio" + t: statistics.median(ratios),
                            "ci" + t: [boot[50], boot[1949]],
                            "p" + t: wilcoxon(diffs).pvalue if arm != "exact" and len(keys) >= 6 and any(diffs) else None})
            summary.append(row)
            f = lambda v: "-" if v is None else f"{v:.3g}"
            print(f"| {arm} | {row['x']:.3f} | {f(row['bits'])} | {row['rho']:.3f} | {row['p_ratio']:.2f} | {row['radius']:.2f} | {row['cells']} | "
                  f"{100 * row['fracH']:.0f}% | {row['callsH']:.0f} | {row['ratioH']:.3f} [{row['ciH'][0]:.3f}, {row['ciH'][1]:.3f}] | {f(row['pH'])} | "
                  f"{100 * row['frac10']:.0f}% | {row['ratio10']:.3f} [{row['ci10'][0]:.3f}, {row['ci10'][1]:.3f}] | {f(row['p10'])} | "
                  f"{row['firstH']:.0f} | {row['gap']:.2f} | {row['gapmed']:.2f} |")
        if mode == "warm":
            # warm cells are few and heavy-tailed: pool the workers (independent streams), each normalised by
            # its instance's exact-arm pooled median; Mann-Whitney vs the exact arm's pooled workers
            from scipy.stats import mannwhitneyu
            print("\npooled workers (calls / instance's exact-arm median; censored at M+1):\n")
            print("| arm | theta_q/theta | workers | hard target: median | p (MWU) | easy target: median | p (MWU) | workers ending at OPT |")
            print("|---|---|---|---|---|---|---|---|")
            pooled = {}
            for t in ("10", "H"):
                base = {i: statistics.median(x if x is not None else cens for d, _ in ex.values() if d["inst"] == i for x in d["reach" + t])
                        for i in {d["inst"] for d, _ in ex.values()}}
                for arm, cells in by.items():
                    pooled[arm, t] = [(x if x is not None else cens) / base[d["inst"]] for d, _ in cells.values()
                                      if d["inst"] in base for x in d["reach" + t]]
            for arm, cells in by.items():
                opt_frac = statistics.mean(v == cal[d["inst"]]["opt"] for d, _ in cells.values() for v in d["final"])
                row = [f"{statistics.median(pooled[arm, t]):.2f} | " + ("-" if arm == "exact" else f"{mannwhitneyu(pooled[arm, t], pooled['exact', t]).pvalue:.3g}")
                       for t in ("10", "H")]
                print(f"| {arm} | {next(iter(cells.values()))[0]['rho']:.3f} | {len(pooled[arm, '10'])} | {row[0]} | {row[1]} | {100 * opt_frac:.0f}% |")
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
    # consolidated dose-response in rho = theta_q/theta (x-arms only; one grid step each)
    cols = sorted({(r["n"], r["mode"]) for r in summary})
    print("\n### calls-to-target ratio vs exact, by theta_q/theta: easy target / hard target (hard-target reach %)\n")
    print("| theta_q/theta | p_q/p | " + " | ".join(f"n={n} {m}" for n, m in cols) + " |")
    print("|" + "---|" * (len(cols) + 2))
    for rho in sorted({round(r["rho"], 3) for r in summary if r["arm"][0] == "x" or r["arm"] == "exact2"}):
        cells = []
        for n, m in cols:
            r = next((r for r in summary if (r["n"], r["mode"]) == (n, m) and round(r["rho"], 3) == rho
                      and (r["arm"][0] == "x" and r["arm"] != "x0.5" or r["arm"] == "exact2")), None)
            cells.append("-" if r is None else f"{r['ratioH']:.2f} / {r['ratio10']:.2f} ({100 * r['frac10']:.0f}%)")
        print(f"| {rho:.3f}{' (noise control)' if rho == 1 else ''} | {rho * rho:.2f} | " + " | ".join(cells) + " |")


def selfcheck():
    for n in (100, 500, 1000, 3000, 10 ** 4, 10 ** 6):
        th, bc = theta_of(n), b_collapse(n)
        assert quantise(th, math.pi / 2 ** (bc + 1)) > 0 and quantise(th, math.pi / 2 ** bc) == 0, n
        assert quantise(th, 0.999 * th) > 0 and quantise(th, 1.001 * th) == 0, n      # the cliff is at eps = theta
        for c in (0.05, 0.15, 0.3, 0.5, 0.9):
            assert abs(quantise(th, c * th) - th) <= c * th * (1 + 1e-12)
    assert abs(quantise(1.0, 0.15) - 0.9) < 1e-12        # the pipeline's 0.30*theta/2 lands on 0.9*theta
    p, w, cap = instance(12, 1)
    brute = max(sum(p[i] for i in range(12) if s >> i & 1) for s in range(1 << 12)
                if sum(w[i] for i in range(12) if s >> i & 1) <= cap)
    assert knapsack_opt(p, w, cap) == brute
    print("selfcheck ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("run", "report", "selfcheck"))
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--mode", choices=("cold", "warm"), default="cold")
    ap.add_argument("--M", type=int, default=2000)
    ap.add_argument("--wall", type=float, default=60.0)      # real.py's cap; M terminates long before on live arms
    ap.add_argument("--instances", type=int, default=3)
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--arms", default="")
    a = ap.parse_args()
    sys.path.insert(0, ROOT)
    {"run": run, "report": report, "selfcheck": selfcheck}[a.cmd](a) if a.cmd != "selfcheck" else selfcheck()
