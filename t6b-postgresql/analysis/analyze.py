# Owner: Personi 2
"""Prodhon TE GJITHA tabelat dhe figurat e paper-it nga results/raw/runs_*.jsonl.

  python -m analysis.analyze            -> results/tables/*.csv|.tex, results/figures/*.pdf|.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

from common.util import ROOT  # noqa: E402

from .stats import compare_groups, summarize, to_latex, wilson  # noqa: E402

STRAT_ORDER = ["logical", "physical", "pitr"]
SCEN_ORDER = ["drop_table", "corrupt_files", "instance_loss"]
LABEL = {"logical": "Logical", "physical": "Physical", "pitr": "PITR",
         "drop_table": "Table drop", "corrupt_files": "Corrupted files",
         "instance_loss": "Instance loss", "pg": "PostgreSQL", "mariadb": "MariaDB"}
COLORS = {"logical": "#4C78A8", "physical": "#F58518", "pitr": "#54A24B"}


def load_runs(raw: Path) -> pd.DataFrame:
    recs = []
    for p in sorted(raw.glob("runs_*.jsonl")):
        for line in p.read_text().splitlines():
            if line.strip():
                recs.append(json.loads(line))
    if not recs:
        raise SystemExit(f"no runs found in {raw}")
    df = pd.DataFrame(recs)
    # nese nje ekzekutim eshte perseritur, mbaj te fundit
    df = df.sort_values("t_run_start").drop_duplicates("run_id", keep="last")
    return df


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(ROOT / "results" / "raw"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--dbms", choices=["pg", "mariadb"], default=None,
                    help="analizo vetem nje DBMS (rezultatet shkojne te results/analysis_<dbms>)")
    a = ap.parse_args()
    if a.out is None:
        a.out = str(ROOT / "results" / (f"analysis_{a.dbms}" if a.dbms else ""))
    raw, out = Path(a.raw), Path(a.out)
    tdir, fdir = out / "tables", out / "figures"
    tdir.mkdir(parents=True, exist_ok=True)
    fdir.mkdir(parents=True, exist_ok=True)

    allruns = load_runs(raw)
    if a.dbms:
        allruns = allruns[allruns["dbms"] == a.dbms]
        if allruns.empty:
            raise SystemExit(f"no runs for {a.dbms} in {raw}")
    sfx = f"_{a.dbms}" if a.dbms else ""
    who = {"pg": "PostgreSQL: ", "mariadb": "MariaDB: "}.get(a.dbms, "")
    errors = allruns[allruns["status"] != "done"]
    df = allruns[allruns["status"] == "done"].copy()
    df["rto_min"] = df["rto_s"] / 60
    df["db_gb"] = df["db_bytes"] / 1e9
    df["restore_mb_s"] = df["db_bytes"] / 1e6 / df["rto_s"]
    df["backup_gb"] = df["backup_bytes"] / 1e9
    for c in ("restore_success",):
        df[c] = df[c].astype(bool)
    main_df = df[df["experiment"] == "main"]
    ok = main_df[main_df["restore_success"]]

    # ---------------- RQ1: RPO / RTO per strategji x skenar ----------------
    keys = ["dbms", "size", "scenario", "strategy"]
    t1 = pd.concat([summarize(ok, keys, m) for m in ("rto_s", "rpo_s", "rpo_tx")])
    t1.to_csv(tdir / "rq1_rpo_rto_summary.csv", index=False)
    compact = t1.pivot_table(index=keys, columns="metric", values=["n", "mean", "sd", "var", "p95"])
    compact.columns = [f"{m}_{s}" for s, m in compact.columns]
    compact = compact.reset_index()
    cols = keys + [c for c in ("rto_s_n", "rto_s_mean", "rto_s_var", "rto_s_p95",
                               "rpo_s_mean", "rpo_s_var", "rpo_s_p95", "rpo_tx_mean") if c in compact]
    to_latex(compact[cols], tdir / "rq1_rpo_rto.tex",
             who + "RTO (s) and RPO (s, transactions) per strategy and loss scenario: repetitions n, mean, variance and P95 (SD and 95\\% CI in the CSV).",
             "tab:rq1" + sfx)

    # Shkalla e suksesit (perfshin deshtimet e rikthimit)
    succ = (main_df.groupby(keys)["restore_success"].agg(["sum", "count"]).reset_index()
            .rename(columns={"sum": "success", "count": "n"}))
    succ["rate"] = succ["success"] / succ["n"]
    succ[["ci_lo", "ci_hi"]] = succ.apply(lambda r: pd.Series(wilson(int(r.success), int(r.n))), axis=1)
    succ.to_csv(tdir / "restore_success_rate.csv", index=False)

    # Testet statistikore mes strategjive
    tests = pd.concat([compare_groups(ok, ["dbms", "size", "scenario"], "strategy", m)
                       for m in ("rto_s", "rpo_s")])
    tests.to_csv(tdir / "rq1_tests_strategy.csv", index=False)

    # Zbulimi i korruptimit nga vete DBMS (input per T6-C)
    if "corruption_detected" in df:
        cd = (df[df["scenario"] == "corrupt_files"].groupby("dbms")["corruption_detected"]
              .agg(["sum", "count"]).reset_index())
        cd.to_csv(tdir / "corruption_detection.csv", index=False)

    # ---------------- RQ2a: shkallezimi me madhesine ----------------
    rows = []
    for (dbms, sc, st), g in ok.groupby(["dbms", "scenario", "strategy"]):
        s = g[g["size"] == "small"]["rto_s"]
        lg = g[g["size"] == "large"]["rto_s"]
        if len(s) and len(lg):
            p = stats.mannwhitneyu(s, lg).pvalue if len(set(s) | set(lg)) > 1 else 1.0
            gb_s, gb_l = g[g["size"] == "small"]["db_gb"].mean(), g[g["size"] == "large"]["db_gb"].mean()
            rows.append({"dbms": dbms, "scenario": sc, "strategy": st,
                         "db_gb_small": gb_s, "db_gb_large": gb_l,
                         "rto_med_small": s.median(), "rto_med_large": lg.median(),
                         "rto_ratio": lg.median() / s.median(), "size_ratio": gb_l / gb_s,
                         "scaling_exponent": np.log(lg.median() / s.median()) / np.log(gb_l / gb_s),
                         "mwu_p": p})
    rq2a = pd.DataFrame(rows)
    rq2a.to_csv(tdir / "rq2_size_scaling.csv", index=False)
    if len(rq2a):
        to_latex(rq2a[["dbms", "scenario", "strategy", "rto_med_small", "rto_med_large",
                       "rto_ratio", "scaling_exponent"]], tdir / "rq2_size_scaling.tex",
                 who + "Scaling of median RTO with database size (exponent 1 = linear).", "tab:rq2a" + sfx)

    # ---------------- RQ2b: ngarkesa e shkrimit ----------------
    wl_size = df[df["experiment"] == "writeload"]["size"].unique()
    wl_scen = df[df["experiment"] == "writeload"]["scenario"].unique()
    wl = df[(df["size"].isin(wl_size)) & (df["scenario"].isin(wl_scen)) & df["restore_success"]]
    if len(wl):
        rq2b = pd.concat([summarize(wl, ["dbms", "scenario", "strategy", "load"], m)
                          for m in ("rpo_s", "rpo_tx", "rto_s")])
        rq2b.to_csv(tdir / "rq2_write_load.csv", index=False)
        compare_groups(wl, ["dbms", "scenario", "strategy"], "load", "rpo_tx").to_csv(
            tdir / "rq2_write_load_tests.csv", index=False)

    # ---------------- RQ3: kostoja e backup-it ----------------
    rq3 = pd.concat([summarize(main_df, ["dbms", "size", "strategy"], m)
                     for m in ("backup_s", "backup_gb", "tps_change_pct", "p95_change_pct",
                               "backup_cpu_pct")])
    rq3.to_csv(tdir / "rq3_backup_cost.csv", index=False)
    rows = []
    for (dbms, size, st), g in main_df.groupby(["dbms", "size", "strategy"]):
        g = g.dropna(subset=["base_p95_ms", "backup_p95_ms"])
        if len(g) >= 2 and (g["backup_p95_ms"] != g["base_p95_ms"]).any():
            p = stats.wilcoxon(g["base_p95_ms"], g["backup_p95_ms"]).pvalue
        else:
            p = np.nan
        rows.append({"dbms": dbms, "size": size, "strategy": st, "n": len(g),
                     "base_p95_ms": g["base_p95_ms"].mean(), "backup_p95_ms": g["backup_p95_ms"].mean(),
                     "base_tps": g["base_tps"].mean(), "backup_tps": g["backup_tps"].mean(),
                     "backup_s": g["backup_s"].mean(), "backup_gb": g["backup_gb"].mean(),
                     "wilcoxon_p": p})
    rq3c = pd.DataFrame(rows)
    rq3c.to_csv(tdir / "rq3_backup_impact.csv", index=False)
    to_latex(rq3c, tdir / "rq3_backup_impact.tex",
             who + "Impact of running a backup on the live workload (paired Wilcoxon, baseline vs. backup window).",
             "tab:rq3" + sfx)

    # ---------------- Figurat ----------------
    fig_rto_box(ok, fdir)
    fig_rpo_bar(ok, fdir)
    fig_scaling(ok, fdir)
    fig_rq3(main_df, fdir)

    # ---------------- Permbledhje ----------------
    summary = {"runs_total": int(len(allruns)), "runs_done": int(len(df)),
               "harness_errors": int(len(errors)),
               "restore_success_rate_main": float(main_df["restore_success"].mean()) if len(main_df) else None,
               "min_n_per_cell": int(main_df.groupby(keys).size().min()) if len(main_df) else 0}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    if len(errors):
        errors[["run_id", "error"]].to_csv(tdir / "harness_errors.csv", index=False)
    print(json.dumps(summary, indent=2))


def _grid(df):
    dbmss = [d for d in ("pg", "mariadb") if d in set(df["dbms"])]
    sizes = [s for s in ("small", "large") if s in set(df["size"])]
    return dbmss, sizes


def fig_rto_box(ok, fdir):
    dbmss, sizes = _grid(ok)
    fig, axes = plt.subplots(len(dbmss), len(sizes), figsize=(3.6 * len(sizes), 2.8 * len(dbmss)),
                             squeeze=False, sharey=False)
    for i, d in enumerate(dbmss):
        for j, s in enumerate(sizes):
            ax = axes[i][j]
            g = ok[(ok.dbms == d) & (ok["size"] == s)]
            pos, data, cols = [], [], []
            for k, sc in enumerate(SCEN_ORDER):
                for m, st in enumerate(STRAT_ORDER):
                    v = g[(g.scenario == sc) & (g.strategy == st)]["rto_s"] / 60
                    if len(v):
                        pos.append(k * 4 + m)
                        data.append(v.values)
                        cols.append(COLORS[st])
            if data:
                bp = ax.boxplot(data, positions=pos, widths=0.8, patch_artist=True)
                for patch, c in zip(bp["boxes"], cols):
                    patch.set_facecolor(c)
            ax.set_xticks([k * 4 + 1 for k in range(3)])
            ax.set_xticklabels([LABEL[s_] for s_ in SCEN_ORDER], fontsize=7)
            ax.set_title(f"{LABEL[d]} - {s}", fontsize=8)
            ax.set_ylabel("RTO (min)", fontsize=7)
            ax.grid(axis="y", alpha=.3)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[s]) for s in STRAT_ORDER]
    fig.legend(handles, [LABEL[s] for s in STRAT_ORDER], loc="lower center", ncol=3, fontsize=7)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    _save(fig, fdir / "fig_rto_boxplot")


def fig_rpo_bar(ok, fdir):
    dbmss, sizes = _grid(ok)
    fig, axes = plt.subplots(1, len(dbmss), figsize=(3.6 * len(dbmss), 2.8), squeeze=False)
    for i, d in enumerate(dbmss):
        ax = axes[0][i]
        g = ok[(ok.dbms == d) & (ok["size"] == sizes[0])]
        for m, st in enumerate(STRAT_ORDER):
            means, sds = [], []
            for sc in SCEN_ORDER:
                v = g[(g.scenario == sc) & (g.strategy == st)]["rpo_s"]
                means.append(v.mean() if len(v) else np.nan)
                sds.append(v.std(ddof=1) if len(v) > 1 else 0)
            ax.bar(np.arange(3) + (m - 1) * 0.27, means, 0.27, yerr=sds, capsize=2,
                   color=COLORS[st], label=LABEL[st])
        ax.set_xticks(range(3))
        ax.set_xticklabels([LABEL[s] for s in SCEN_ORDER], fontsize=7)
        ax.set_ylabel("RPO (s of lost writes)", fontsize=7)
        ax.set_title(f"{LABEL[d]} - {sizes[0]}", fontsize=8)
        ax.grid(axis="y", alpha=.3)
    axes[0][0].legend(fontsize=7)
    fig.tight_layout()
    _save(fig, fdir / "fig_rpo_bar")


def fig_scaling(ok, fdir):
    fig, ax = plt.subplots(figsize=(3.6, 2.8))
    for (d, st), g in ok[ok.scenario == "instance_loss"].groupby(["dbms", "strategy"]):
        m = g.groupby("size").agg(gb=("db_gb", "mean"), rto=("rto_s", "median")).sort_values("gb")
        ax.plot(m["gb"], m["rto"] / 60, marker="o" if d == "pg" else "s",
                ls="-" if d == "pg" else "--", color=COLORS[st], label=f"{LABEL[d]} {LABEL[st]}")
    ax.set_xlabel("Database size (GB)", fontsize=7)
    ax.set_ylabel("Median RTO (min), instance loss", fontsize=7)
    ax.legend(fontsize=6)
    ax.grid(alpha=.3)
    fig.tight_layout()
    _save(fig, fdir / "fig_rto_scaling")


def fig_rq3(main_df, fdir):
    g = main_df.groupby(["dbms", "strategy"])["p95_change_pct"].agg(["mean", "std"]).reset_index()
    fig, ax = plt.subplots(figsize=(3.6, 2.6))
    for i, d in enumerate([x for x in ("pg", "mariadb") if x in set(g.dbms)]):
        for m, st in enumerate(STRAT_ORDER):
            r = g[(g.dbms == d) & (g.strategy == st)]
            if len(r):
                ax.bar(i + (m - 1) * 0.27, r["mean"].iloc[0], 0.27, yerr=r["std"].iloc[0],
                       capsize=2, color=COLORS[st], label=LABEL[st] if i == 0 else None)
    ax.set_xticks(range(len(set(g.dbms))))
    ax.set_xticklabels([LABEL[x] for x in ("pg", "mariadb") if x in set(g.dbms)], fontsize=7)
    ax.set_ylabel("P95 latency change during backup (%)", fontsize=7)
    ax.axhline(0, color="k", lw=.5)
    ax.legend(fontsize=7)
    ax.grid(axis="y", alpha=.3)
    fig.tight_layout()
    _save(fig, fdir / "fig_rq3_latency")


def _save(fig, stem: Path):
    fig.savefig(stem.with_suffix(".pdf"))
    fig.savefig(stem.with_suffix(".png"), dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    main()
