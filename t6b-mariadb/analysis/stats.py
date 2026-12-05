from __future__ import annotations
import math
import numpy as np
import pandas as pd
from scipy import stats


def summarize(
    df: pd.DataFrame, keys: list[str], metric: str
) -> pd.DataFrame:

    def f(x: pd.Series) -> pd.Series:
        x = x.dropna().astype(float)
        n = len(x)
        mean = x.mean() if n else np.nan
        sd = x.std(ddof=1) if n > 1 else np.nan
        if n > 1 and sd > 0:
            h = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
            lo, hi = (mean - h, mean + h)
        else:
            lo = hi = mean
        return pd.Series(
            {
                "n": n,
                "mean": mean,
                "sd": sd,
                "var": sd**2 if n > 1 else np.nan,
                "median": x.median() if n else np.nan,
                "p95": x.quantile(0.95) if n else np.nan,
                "min": x.min() if n else np.nan,
                "max": x.max() if n else np.nan,
                "ci95_lo": lo,
                "ci95_hi": hi,
                "cv_pct": 100 * sd / mean if n > 1 and mean else np.nan,
            }
        )

    out = df.groupby(keys)[metric].apply(f).unstack()
    out.insert(0, "metric", metric)
    return out.reset_index()


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def cliffs_delta(a, b) -> float:
    a, b = (np.asarray(a, float), np.asarray(b, float))
    if len(a) == 0 or len(b) == 0:
        return np.nan
    gt = sum((x > y for x in a for y in b))
    lt = sum((x < y for x in a for y in b))
    return (gt - lt) / (len(a) * len(b))



def holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = np.argsort(pvals)
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        val = min(1.0, (m - rank) * pvals[i])
        running = max(running, val)
        adj[i] = running
    return adj


def compare_groups(
    df: pd.DataFrame, keys: list[str], factor: str, metric: str
) -> pd.DataFrame:
    rows = []
    for gkey, g in df.groupby(keys):
        gkey = gkey if isinstance(gkey, tuple) else (gkey,)
        levels = sorted(g[factor].unique())
        samples = [
            g.loc[g[factor] == lv, metric].dropna().astype(float).values
            for lv in levels
        ]
        samples_ok = [s for s in samples if len(s) > 0]
        kw_p = np.nan
        if (
            len(samples_ok) >= 2
            and len({v for s in samples_ok for v in s}) > 1
        ):
            kw_p = stats.kruskal(*samples_ok).pvalue
        pairs, ps = ([], [])
        for i in range(len(levels)):
            for j in range(i + 1, len(levels)):
                a, b = (samples[i], samples[j])
                if len(a) and len(b) and (len(set(a) | set(b)) > 1):
                    p = stats.mannwhitneyu(
                        a, b, alternative="two-sided"
                    ).pvalue
                else:
                    p = 1.0
                pairs.append(
                    (
                        levels[i],
                        levels[j],
                        cliffs_delta(a, b),
                        np.median(a) if len(a) else np.nan,
                        np.median(b) if len(b) else np.nan,
                    )
                )
                ps.append(p)
        adj = holm(ps) if ps else []
        for (la, lb, d, ma, mb), p, pa in zip(pairs, ps, adj):
            rows.append(
                {
                    **dict(zip(keys, gkey)),
                    "metric": metric,
                    "factor": factor,
                    "kruskal_p": kw_p,
                    "a": la,
                    "b": lb,
                    "median_a": ma,
                    "median_b": mb,
                    "mwu_p": p,
                    "mwu_p_holm": pa,
                    "cliffs_delta": d,
                }
            )
    return pd.DataFrame(rows)


def to_latex(
    df: pd.DataFrame,
    path,
    caption: str,
    label: str,
    floatfmt: str = "{:.2f}",
) -> None:
    cols = list(df.columns)

    def fmt(v):
        if isinstance(v, float):
            return "--" if math.isnan(v) else floatfmt.format(v)
        return str(v).replace("_", "\\_")

    wide = len(cols) > 7
    env = "table*" if wide else "table"
    width = "\\textwidth" if wide else "\\columnwidth"
    lines = [
        f"\\begin{{{env}}}[t]",
        "\\centering",
        "\\footnotesize",
        f"\\caption{{{caption}}}",
        f"\\label{{{label}}}",
        f"\\resizebox{{{width}}}{{!}}{{%",
        "\\begin{tabular}{" + "l" * len(cols) + "}",
        "\\hline",
        " & ".join((c.replace("_", "\\_") for c in cols)) + " \\\\",
        "\\hline",
    ]
    for _, r in df.iterrows():
        lines.append(" & ".join((fmt(r[c]) for c in cols)) + " \\\\")
    lines += ["\\hline", "\\end{tabular}}", f"\\end{{{env}}}"]
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")

