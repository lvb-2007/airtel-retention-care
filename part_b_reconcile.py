"""Part B: recompute q02, q03, q05, q07, q08 in pandas and q07 in DuckDB.

Rounding note: SQLite's ROUND rounds a half away from zero, while pandas rounds
a half to the even digit. The two engines can therefore differ by exactly 0.01
(for example S1861 in q08: SQLite -15.63 against pandas -15.62). A literal
abs(a - b) <= 0.01 fails on such a difference because of floating-point error,
so every numeric comparison allows abs(a - b) <= 0.01 + 1e-9.
"""
import re
import sqlite3
import time

import duckdb
import numpy as np
import pandas as pd

TOL = 0.01 + 1e-9
CAT = "category"  # name of the ticket category column


def connect():
    con = sqlite3.connect("data/care.db")
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_queries():
    text = open("queries.sql", encoding="utf-8").read()
    parts = re.split(r"^--\s*name:\s*(\w+)\s*$", text, flags=re.M)
    return {n: s.strip().rstrip(";") for n, s in zip(parts[1::2], parts[2::2])}


def timed(fn):
    start = time.perf_counter()
    out = fn()
    return out, round(time.perf_counter() - start, 4)


def same(a, b, keys):
    if keys:
        a = a.sort_values(keys)
        b = b.sort_values(keys)
    a = a.reset_index(drop=True)
    b = b.reset_index(drop=True)
    if len(a) != len(b) or list(a.columns) != list(b.columns):
        return False
    for c in a.columns:
        if pd.api.types.is_numeric_dtype(a[c]) and pd.api.types.is_numeric_dtype(b[c]):
            if not np.allclose(a[c].astype(float), b[c].astype(float),
                               atol=TOL, rtol=0, equal_nan=True):
                return False
        elif not a[c].astype(str).equals(b[c].astype(str)):
            return False
    return True


# ---------------------------------------------------------------- pandas
def p_q02(subs, plans):
    m = subs.merge(plans[["plan_id"]], on="plan_id", how="inner")
    g = m.groupby("plan_id").agg(
        subscribers=("subscriber_id", "count"),
        avg_charges_inr=("monthly_charges_inr", "mean"),
        churned=("churned", "sum")).reset_index()
    g["churn_rate_pct"] = (100.0 * g["churned"] / g["subscribers"]).round(2)
    g["avg_charges_inr"] = g["avg_charges_inr"].round(2)
    return g[["plan_id", "subscribers", "avg_charges_inr", "churn_rate_pct"]]


def p_q03(subs, plans):
    m = plans.merge(subs[["subscriber_id", "plan_id"]], on="plan_id", how="left")
    g = m.groupby(["plan_id", "plan_name"], as_index=False)["subscriber_id"].count()
    return g.rename(columns={"subscriber_id": "subscribers"})


def p_q05(tickets):
    cat = tickets[CAT].str.lower()
    billing = set(tickets.loc[cat == "billing", "subscriber_id"])
    router = set(tickets.loc[cat == "router", "subscriber_id"])
    return pd.DataFrame([{
        "n_union_all": len(billing) + len(router),
        "n_union": len(billing | router),
        "n_intersect": len(billing & router),
        "n_billing_only": len(billing - router)}])


def p_q07(subs):
    d = subs[["city", "subscriber_id", "monthly_charges_inr"]].sort_values(
        ["city", "monthly_charges_inr", "subscriber_id"],
        ascending=[True, False, True]).copy()
    g = d.groupby("city")["monthly_charges_inr"]
    d["row_num"] = d.groupby("city").cumcount() + 1
    d["rnk"] = g.rank(method="min", ascending=False).astype(int)
    d["dense_rnk"] = g.rank(method="dense", ascending=False).astype(int)
    d["city_avg_charges_inr"] = g.transform("mean").round(2)
    return d[d["row_num"] <= 3].reset_index(drop=True)


def p_q08(usage):
    u = usage.sort_values(["subscriber_id", "month"]).copy()
    g = u.groupby("subscriber_id")["usage_gb"]
    u["usage_sep_gb"] = g.shift(1)
    u["avg3"] = g.rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
    last = u[u["month"] == u["month"].max()].copy()
    sep = last["usage_sep_gb"].replace(0, np.nan)
    last["usage_change_pct"] = (100.0 * (last["usage_gb"] - sep) / sep).round(2)
    last["usage_3m_avg_gb"] = last["avg3"].round(2)
    last = last.rename(columns={"usage_gb": "usage_oct_gb"})
    return last[["subscriber_id", "usage_oct_gb", "usage_sep_gb",
                 "usage_change_pct", "usage_3m_avg_gb"]].reset_index(drop=True)


# ---------------------------------------------------------------- duckdb
# DuckDB finds a DataFrame by the name of a variable in the calling function,
# so each query lives in a function whose parameter has the table's name.
def d_q07(subs):
    return duckdb.sql("""
        SELECT * FROM (
            SELECT city, subscriber_id, monthly_charges_inr,
                   ROW_NUMBER() OVER (PARTITION BY city ORDER BY monthly_charges_inr DESC, subscriber_id) AS row_num,
                   RANK() OVER (PARTITION BY city ORDER BY monthly_charges_inr DESC) AS rnk,
                   DENSE_RANK() OVER (PARTITION BY city ORDER BY monthly_charges_inr DESC) AS dense_rnk,
                   ROUND(AVG(monthly_charges_inr) OVER (PARTITION BY city), 2) AS city_avg_charges_inr
            FROM subs
        ) WHERE row_num <= 3
    """).df()


def d_q08(usage):
    return duckdb.sql("""
        WITH w AS (
            SELECT subscriber_id, month, usage_gb AS usage_oct_gb,
                   LAG(usage_gb) OVER (PARTITION BY subscriber_id ORDER BY month) AS usage_sep_gb,
                   AVG(usage_gb) OVER (PARTITION BY subscriber_id ORDER BY month
                                       ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS avg3
            FROM usage)
        SELECT subscriber_id, usage_oct_gb, usage_sep_gb,
               ROUND(100.0 * (usage_oct_gb - usage_sep_gb) / NULLIF(usage_sep_gb, 0), 2) AS usage_change_pct,
               ROUND(avg3, 2) AS usage_3m_avg_gb
        FROM w WHERE month = (SELECT MAX(month) FROM usage)
        ORDER BY subscriber_id
    """).df()


def main():
    Q = get_queries()
    con = connect()
    subs = pd.read_sql_query("SELECT * FROM subscribers", con)
    plans = pd.read_sql_query("SELECT * FROM plans", con)
    tickets = pd.read_sql_query("SELECT * FROM tickets", con)
    usage = pd.read_sql_query("SELECT * FROM monthly_usage", con)

    if subs.empty:
        raise SystemExit("data/care.db is empty. Run: python build_db.py")

    def sql(name):
        return pd.read_sql_query(Q[name], con)

    recon = []

    def check(query, engine, a, b, keys):
        recon.append((query, engine, len(a), len(b), same(a, b, keys)))

    check("q02_plan_summary", "pandas", sql("q02_plan_summary"), p_q02(subs, plans), ["plan_id"])
    check("q03_plan_leftjoin", "pandas", sql("q03_plan_leftjoin"), p_q03(subs, plans), ["plan_id"])
    check("q05_set_operations", "pandas", sql("q05_set_operations"), p_q05(tickets), [])
    check("q07_top_per_city", "pandas", sql("q07_top_per_city"), p_q07(subs), ["city", "row_num"])
    check("q08_usage_trend", "pandas", sql("q08_usage_trend"), p_q08(usage), ["subscriber_id"])
    check("q07_top_per_city", "duckdb", sql("q07_top_per_city"), d_q07(subs), ["city", "row_num"])

    pd.DataFrame(recon, columns=["query", "engine", "rows_sql", "rows_other", "match"]).to_csv(
        "outputs/sql_pandas_reconciliation.csv", index=False)

    # q01 without LIMIT/OFFSET
    unpaged = re.sub(r"\s+LIMIT\s+\d+(\s+OFFSET\s+\d+)?\s*$", "", Q["q01_filter"], flags=re.I)
    n = con.execute(f"SELECT COUNT(*) FROM ({unpaged})").fetchone()[0]
    with open("outputs/q01_unpaged_rows.txt", "w") as f:
        f.write(f"{n}\n")

    # engine timings for q07 and q08
    timing = []
    jobs = (
        ("q07", "q07_top_per_city", lambda: p_q07(subs), lambda: d_q07(subs)),
        ("q08", "q08_usage_trend", lambda: p_q08(usage), lambda: d_q08(usage)),
    )
    for short, name, pfn, dfn in jobs:
        timing.append(("sqlite", short, timed(lambda: sql(name))[1]))
        timing.append(("pandas", short, timed(pfn)[1]))
        timing.append(("duckdb", short, timed(dfn)[1]))
    pd.DataFrame(timing, columns=["engine", "query", "seconds"]).to_csv(
        "outputs/engine_comparison.csv", index=False)


if __name__ == "__main__":
    main()
    