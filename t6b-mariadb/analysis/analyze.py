from __future__ import annotations
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from common.util import ROOT
from .stats import compare_groups, summarize, to_latex, wilson

STRATS = ["logical", "physical", "pitr"]
SCENS = ["drop_table", "corrupt_files", "instance_loss"]
LABEL = {"logical": "Logical", "physical": "Physical", "pitr": "PITR",
         "drop_table": "Table drop", "corrupt_files": "Corrupted files",
         "instance_loss": "Instance loss", "pg": "PostgreSQL",
         "mariadb": "MariaDB"}
COLORS = {"logical": "#4C78A8", "physical": "#F58518", "pitr": "#54A24B"}
KEYS = ["dbms", "size", "scenario", "strategy"]


def load_runs(raw):
    recs = []
    for p in sorted(Path(raw).glob("runs_*.jsonl")):
        for line in p.read_text().splitlines():
            if line.strip():
                recs.append(json.loads(line))
    if not recs:
        raise SystemExit(f"no runs found in {raw}")
    df = pd.DataFrame(recs).sort_values("t_run_start")
    return df.drop_duplicates("run_id", keep="last")


def save(fig, stem):
    fig.savefig(stem.with_suffix(".pdf"))
    fig.savefig(stem.with_suffix(".png"), dpi=200)
    plt.close(fig)


def rq1(main_df, ok, tdir, sfx, who):
    t1 = pd.concat([summarize(ok, KEYS, m)
                    for m in ("rto_s", "rpo_s", "rpo_tx")])
    t1.to_csv(tdir / "rq1_rpo_rto_summary.csv", index=False)
    c = t1.pivot_table(index=KEYS, columns="metric",
                       values=["n", "mean", "var", "p95"])
    c.columns = [f"{m}_{s}" for s, m in c.columns]
    c = c.reset_index()
    want = ["rto_s_n", "rto_s_mean", "rto_s_var", "rto_s_p95",
            "rpo_s_mean", "rpo_s_var", "rpo_s_p95", "rpo_tx_mean"]
    to_latex(c[KEYS + [w for w in want if w in c]],
             tdir / "rq1_rpo_rto.tex",
             who + "RTO (s) and RPO (s, transactions): repetitions n, "
             "mean, variance and P95 (SD and 95\\% CI in the CSV).",
             "tab:rq1" + sfx)
    s = (main_df.groupby(KEYS)["restore_success"].agg(["sum", "count"])
         .reset_index().rename(columns={"sum": "success", "count": "n"}))
    s["rate"] = s["success"] / s["n"]
    ci = [wilson(int(a), int(b)) for a, b in zip(s["success"], s["n"])]
    s["ci_lo"] = [x[0] for x in ci]
    s["ci_hi"] = [x[1] for x in ci]
    s.to_csv(tdir / "restore_success_rate.csv", index=False)
    pd.concat([compare_groups(ok, ["dbms", "size", "scenario"],
                              "strategy", m) for m in ("rto_s", "rpo_s")]
              ).to_csv(tdir / "rq1_tests_strategy.csv", index=False)
    if "corruption_detected" in main_df:
        cd = main_df[main_df["scenario"] == "corrupt_files"]
        (cd.groupby("dbms")["corruption_detected"].agg(["sum", "count"])
         .reset_index().to_csv(tdir / "corruption_detection.csv",
                               index=False))


def rq2(df, ok, tdir, sfx, who):
    rows = []
    for (d, sc, st), g in ok.groupby(["dbms", "scenario", "strategy"]):
        s = g[g["size"] == "small"]["rto_s"]
        lg = g[g["size"] == "large"]["rto_s"]
        if not (len(s) and len(lg)):
            continue
        p = stats.mannwhitneyu(s, lg).pvalue if len(set(s) | set(lg)) > 1 else 1.0
        gs = g[g["size"] == "small"]["db_gb"].mean()
        gl = g[g["size"] == "large"]["db_gb"].mean()
        rows.append({"dbms": d, "scenario": sc, "strategy": st,
                     "db_gb_small": gs, "db_gb_large": gl,
                     "rto_med_small": s.median(), "rto_med_large": lg.median(),
                     "rto_ratio": lg.median() / s.median(),
                     "size_ratio": gl / gs,
                     "scaling_exponent": np.log(lg.median() / s.median())
                     / np.log(gl / gs), "mwu_p": p})
    r = pd.DataFrame(rows)
    r.to_csv(tdir / "rq2_size_scaling.csv", index=False)
    if len(r):
        to_latex(r[["dbms", "scenario", "strategy", "rto_med_small",
                    "rto_med_large", "rto_ratio", "scaling_exponent"]],
                 tdir / "rq2_size_scaling.tex",
                 who + "Scaling of median RTO with database size "
                 "(exponent 1 = linear).", "tab:rq2a" + sfx)
    wl_runs = df[df["experiment"] == "writeload"]
    wl = df[df["size"].isin(wl_runs["size"].unique())
            & df["scenario"].isin(wl_runs["scenario"].unique())
            & df["restore_success"]]
    if len(wl):
        k = ["dbms", "scenario", "strategy", "load"]
        pd.concat([summarize(wl, k, m) for m in ("rpo_s", "rpo_tx", "rto_s")]
                  ).to_csv(tdir / "rq2_write_load.csv", index=False)
        compare_groups(wl, k[:3], "load", "rpo_tx").to_csv(
            tdir / "rq2_write_load_tests.csv", index=False)


def rq3(main_df, tdir, sfx, who):
    k = ["dbms", "size", "strategy"]
    pd.concat([summarize(main_df, k, m) for m in
               ("backup_s", "backup_gb", "tps_change_pct",
                "p95_change_pct", "backup_cpu_pct")]
              ).to_csv(tdir / "rq3_backup_cost.csv", index=False)
    rows = []
    for (d, size, st), g in main_df.groupby(k):
        g = g.dropna(subset=["base_p95_ms", "backup_p95_ms"])
        p = np.nan
        if len(g) >= 2 and (g["backup_p95_ms"] != g["base_p95_ms"]).any():
            p = stats.wilcoxon(g["base_p95_ms"], g["backup_p95_ms"]).pvalue
        rows.append({"dbms": d, "size": size, "strategy": st, "n": len(g),
                     "base_p95_ms": g["base_p95_ms"].mean(),
                     "backup_p95_ms": g["backup_p95_ms"].mean(),
                     "base_tps": g["base_tps"].mean(),
                     "backup_tps": g["backup_tps"].mean(),
                     "backup_s": g["backup_s"].mean(),
                     "backup_gb": g["backup_gb"].mean(), "wilcoxon_p": p})
    r = pd.DataFrame(rows)
    r.to_csv(tdir / "rq3_backup_impact.csv", index=False)
    to_latex(r, tdir / "rq3_backup_impact.tex",
             who + "Impact of running a backup on the live workload "
             "(paired Wilcoxon, baseline vs. backup window).",
             "tab:rq3" + sfx)


def figures(ok, main_df, fdir):
    dbs = [d for d in ("pg", "mariadb") if d in set(ok["dbms"])]
    sizes = [s for s in ("small", "large") if s in set(ok["size"])]
    fig, ax = plt.subplots(len(dbs), len(sizes), squeeze=False,
                           figsize=(3.6 * len(sizes), 2.8 * len(dbs)))
    for i, d in enumerate(dbs):
        for j, s in enumerate(sizes):
            a = ax[i][j]
            g = ok[(ok["dbms"] == d) & (ok["size"] == s)]
            pos, data, cols = [], [], []
            for k, sc in enumerate(SCENS):
                for m, st in enumerate(STRATS):
                    v = g[(g["scenario"] == sc) & (g["strategy"] == st)]
                    if len(v):
                        pos.append(k * 4 + m)
                        data.append(v["rto_s"].values / 60)
                        cols.append(COLORS[st])
            if data:
                bp = a.boxplot(data, positions=pos, widths=0.8,
                               patch_artist=True)
                for patch, c in zip(bp["boxes"], cols):
                    patch.set_facecolor(c)
            a.set_xticks([k * 4 + 1 for k in range(3)])
            a.set_xticklabels([LABEL[x] for x in SCENS], fontsize=7)
            a.set_title(f"{LABEL[d]} - {s}", fontsize=8)
            a.set_ylabel("RTO (min)", fontsize=7)
            a.grid(axis="y", alpha=0.3)
    fig.legend([plt.Rectangle((0, 0), 1, 1, color=COLORS[s]) for s in STRATS],
               [LABEL[s] for s in STRATS], loc="lower center", ncol=3,
               fontsize=7)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    save(fig, fdir / "fig_rto_boxplot")
    fig, ax = plt.subplots(1, len(dbs), squeeze=False,
                           figsize=(3.6 * len(dbs), 2.8))
    for i, d in enumerate(dbs):
        a = ax[0][i]
        g = ok[(ok["dbms"] == d) & (ok["size"] == sizes[0])]
        for m, st in enumerate(STRATS):
            vals = [g[(g["scenario"] == sc) & (g["strategy"] == st)]["rpo_s"]
                    for sc in SCENS]
            a.bar(np.arange(3) + (m - 1) * 0.27,
                  [v.mean() if len(v) else np.nan for v in vals], 0.27,
                  yerr=[v.std(ddof=1) if len(v) > 1 else 0 for v in vals],
                  capsize=2, color=COLORS[st], label=LABEL[st])
        a.set_xticks(range(3))
        a.set_xticklabels([LABEL[x] for x in SCENS], fontsize=7)
        a.set_ylabel("RPO (s of lost writes)", fontsize=7)
        a.set_title(f"{LABEL[d]} - {sizes[0]}", fontsize=8)
        a.grid(axis="y", alpha=0.3)
    ax[0][0].legend(fontsize=7)
    fig.tight_layout()
    save(fig, fdir / "fig_rpo_bar")
    fig, a = plt.subplots(figsize=(3.6, 2.8))
    for (d, st), g in ok[ok["scenario"] == "instance_loss"].groupby(
            ["dbms", "strategy"]):
        m = g.groupby("size").agg(gb=("db_gb", "mean"),
                                  rto=("rto_s", "median")).sort_values("gb")
        a.plot(m["gb"], m["rto"] / 60, marker="o" if d == "pg" else "s",
               color=COLORS[st], label=f"{LABEL[d]} {LABEL[st]}")
    a.set_xlabel("Database size (GB)", fontsize=7)
    a.set_ylabel("Median RTO (min), instance loss", fontsize=7)
    a.legend(fontsize=6)
    a.grid(alpha=0.3)
    fig.tight_layout()
    save(fig, fdir / "fig_rto_scaling")
    g = main_df.groupby(["dbms", "strategy"])["p95_change_pct"].agg(
        ["mean", "std"]).reset_index()
    fig, a = plt.subplots(figsize=(3.6, 2.6))
    for i, d in enumerate(dbs):
        for m, st in enumerate(STRATS):
            r = g[(g["dbms"] == d) & (g["strategy"] == st)]
            if len(r):
                a.bar(i + (m - 1) * 0.27, r["mean"].iloc[0], 0.27,
                      yerr=r["std"].iloc[0], capsize=2, color=COLORS[st],
                      label=LABEL[st] if i == 0 else None)
    a.set_xticks(range(len(dbs)))
    a.set_xticklabels([LABEL[d] for d in dbs], fontsize=7)
    a.set_ylabel("P95 latency change during backup (%)", fontsize=7)
    a.axhline(0, color="k", lw=0.5)
    a.legend(fontsize=7)
    a.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    save(fig, fdir / "fig_rq3_latency")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(ROOT / "results" / "raw"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--dbms", choices=["pg", "mariadb"], default=None)
    a = ap.parse_args()
    out = Path(a.out or ROOT / "results" /
               (f"analysis_{a.dbms}" if a.dbms else ""))
    tdir, fdir = out / "tables", out / "figures"
    tdir.mkdir(parents=True, exist_ok=True)
    fdir.mkdir(parents=True, exist_ok=True)
    allruns = load_runs(a.raw)
    if a.dbms:
        allruns = allruns[allruns["dbms"] == a.dbms]
    sfx = f"_{a.dbms}" if a.dbms else ""
    who = {"pg": "PostgreSQL: ", "mariadb": "MariaDB: "}.get(a.dbms, "")
    errors = allruns[allruns["status"] != "done"]
    df = allruns[allruns["status"] == "done"].copy()
    df["db_gb"] = df["db_bytes"] / 1e9
    df["backup_gb"] = df["backup_bytes"] / 1e9
    df["restore_success"] = df["restore_success"].astype(bool)
    main_df = df[df["experiment"] == "main"]
    ok = main_df[main_df["restore_success"]]
    rq1(main_df, ok, tdir, sfx, who)
    rq2(df, ok, tdir, sfx, who)
    rq3(main_df, tdir, sfx, who)
    figures(ok, main_df, fdir)
    summary = {"runs_total": int(len(allruns)), "runs_done": int(len(df)),
               "harness_errors": int(len(errors)),
               "restore_success_rate_main":
                   float(main_df["restore_success"].mean())
                   if len(main_df) else None,
               "min_n_per_cell":
                   int(main_df.groupby(KEYS).size().min())
                   if len(main_df) else 0}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    if len(errors):
        errors[["run_id", "error"]].to_csv(tdir / "harness_errors.csv",
                                           index=False)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
