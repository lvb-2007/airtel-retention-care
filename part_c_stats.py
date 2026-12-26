"""Part C: descriptive statistics, sampling, hypothesis tests, intervals, error rates."""
import json
import os

import numpy as np
import pandas as pd
from scipy import stats

METROS = ["Bengaluru", "Delhi", "Hyderabad", "Mumbai"]


def load_tickets():
    t = pd.read_csv("data/clean/tickets.csv")
    if "city" not in t.columns:
        subs = pd.read_csv("data/clean/subscribers.csv", usecols=["subscriber_id", "city"])
        t = t.merge(subs, on="subscriber_id", how="left")
    return t


def main():
    os.makedirs("outputs", exist_ok=True)
    tickets = load_tickets()
    closed = tickets[tickets["resolution_hours"].notna()].reset_index(drop=True)
    x = closed["resolution_hours"].astype(float)
    v = x.to_numpy()
    n = len(v)

    # ---------------------------------------------------- descriptives
    q1, q3 = x.quantile(0.25), x.quantile(0.75)
    desc = [
        ("n", n),
        ("mean", round(x.mean(), 2)),
        ("median", round(x.median(), 2)),
        ("std_sample", round(x.std(ddof=1), 2)),
        ("std_population", round(x.std(ddof=0), 2)),
        ("skew", round(x.skew(), 2)),
        ("q1", round(q1, 2)),
        ("q3", round(q3, 2)),
    ]
    pd.DataFrame(desc, columns=["metric", "value"]).to_csv("outputs/descriptives.csv", index=False)

    # ---------------------------------------------------------- outliers
    iqr = q3 - q1
    out = [("iqr", k, int((x > q3 + k * iqr).sum())) for k in (1.0, 1.5, 3.0)]
    z = (x - x.mean()) / x.std(ddof=0)
    out.append(("zscore", 3, int((z.abs() > 3).sum())))
    pd.DataFrame(out, columns=["method", "parameter", "count"]).to_csv(
        "outputs/outliers.csv", index=False)

    # ---------------------------------------------------------- sampling
    pop_mean = x.mean()
    pop_city = closed["city"].value_counts(normalize=True)

    def sample_row(method, s):
        share = s["city"].value_counts(normalize=True).reindex(pop_city.index, fill_value=0)
        tvd = 0.5 * float((share - pop_city).abs().sum())
        return (method, len(s), round(abs(s["resolution_hours"].mean() - pop_mean), 2), round(tvd, 3))

    srs = closed.sample(400, random_state=7)
    strat = closed.groupby("city", group_keys=False).sample(frac=400 / len(closed), random_state=7)
    conv = closed.sort_values(["city", "ticket_id"]).head(400)
    pd.DataFrame([sample_row("srs", srs), sample_row("stratified", strat),
                  sample_row("convenience", conv)],
                 columns=["method", "n", "mean_error", "city_tvd"]).to_csv(
        "outputs/sampling.csv", index=False)

    # --------------------------------------------------------------- CLT
    rng = np.random.default_rng(42)
    means = np.array([rng.choice(v, size=50, replace=True).mean() for _ in range(500)])
    se = x.std(ddof=0) / np.sqrt(50)
    emp = means.std(ddof=1)
    clt = {
        "empirical_sd_of_means": round(float(emp), 3),
        "theoretical_se": round(float(se), 3),
        "ratio": round(float(emp / se), 3),
        "skew_of_means": round(float(pd.Series(means).skew()), 3),
        "skew_of_population": round(float(x.skew()), 3),
    }
    with open("outputs/clt.json", "w", encoding="utf-8") as f:
        json.dump(clt, f, indent=2)

    # -------------------------------------------------- hypothesis tests
    tests = []

    def add(test_id, desc_, stat, df, p):
        tests.append((test_id, desc_, round(float(stat), 4), df, float(p),
                      "reject_H0" if p < 0.05 else "fail_to_reject_H0"))

    # T1 one-sample
    t1 = (x.mean() - 24) / (x.std(ddof=1) / np.sqrt(n))
    add("T1", "one-sample t: mean resolution = 24h", t1, n - 1, 2 * stats.t.sf(abs(t1), n - 1))

    # T2 weekday vs weekend
    dow = pd.to_datetime(closed["created_at"], errors="coerce").dt.dayofweek
    a, b = x[dow < 5], x[dow >= 5]
    t2 = (a.mean() - b.mean()) / np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    df2 = len(a) + len(b) - 2
    add("T2", "two-sample t: weekday vs weekend", t2, df2, 2 * stats.t.sf(abs(t2), df2))

    # T3 paired, agents
    agents = pd.read_csv("data/agents.csv")
    d = (agents["hours_before"] - agents["hours_after"]).to_numpy(dtype=float)
    t3 = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    add("T3", "paired t: hours_before - hours_after", t3, len(d) - 1,
        2 * stats.t.sf(abs(t3), len(d) - 1))

    # T4 ANOVA
    metro = closed[closed["city"].isin(METROS)]
    groups = [g["resolution_hours"].to_numpy(dtype=float) for _, g in metro.groupby("city")]
    f, p4 = stats.f_oneway(*groups)
    add("T4", "one-way ANOVA across four metro cities", f, len(groups) - 1, p4)

    # T5 chi-square
    table = pd.crosstab(metro["city"], metro["channel"])
    chi2, p5, dof, _ = stats.chi2_contingency(table)
    add("T5", "chi-square: channel independent of city", chi2, dof, p5)

    pd.DataFrame(tests, columns=["test_id", "description", "statistic", "df",
                                 "p_value", "decision"]).to_csv(
        "outputs/hypothesis_tests.csv", index=False)

    # ------------------------------------------------ confidence intervals
    rows = []
    for city in METROS:
        s = closed.loc[closed["city"] == city, "resolution_hours"].astype(float)
        m, sd, k = s.mean(), s.std(ddof=1), len(s)
        half = stats.t.ppf(0.975, k - 1) * sd / np.sqrt(k)
        rows.append((city, k, round(m, 2), round(m - half, 2), round(m + half, 2)))
    pd.DataFrame(rows, columns=["city", "n", "mean", "ci_low", "ci_high"]).to_csv(
        "outputs/confidence_intervals.csv", index=False)

    # ------------------------------------------------------- error rates
    rates = []
    for true_mean, size in [(24, 40), (28, 40), (24, 160), (28, 160)]:
        pop = v - v.mean() + true_mean
        rng = np.random.default_rng(11)
        crit = stats.t.ppf(0.975, size - 1)
        rejects = 0
        for _ in range(2000):
            s = rng.choice(pop, size=size, replace=True)
            t = (s.mean() - 24) / (s.std(ddof=1) / np.sqrt(size))
            rejects += abs(t) > crit
        rates.append((true_mean, size, rejects / 2000))
    pd.DataFrame(rates, columns=["true_mean", "sample_size", "rejection_rate"]).to_csv(
        "outputs/error_rates.csv", index=False)


if __name__ == "__main__":
    main()
    