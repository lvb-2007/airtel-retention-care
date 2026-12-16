"""Part A: audit, validate and clean subscribers, tickets and usage."""
import hashlib
import json
import os
import random
from collections import Counter

import numpy as np
import pandas as pd

from mock_api import MockTicketAPI
from part_a_ingest import fetch_all
from schema_check import SCHEMA, validate_record

MISSING_TOKENS = {"", "NA", "null", "None"}
RAW_SUBSCRIBERS = "data/raw_subscribers.csv"
PLANS = "data/plans.csv"
RAW_USAGE = "data/monthly_usage.csv"  # check the name with: ls data

OUT_COLUMNS = [
    "subscriber_id", "name", "phone", "city", "plan_id", "contract",
    "tenure_months", "monthly_charges_inr", "support_calls_30d", "autopay",
    "signup_date", "cancellation_reason", "retention_offer_declined", "churned",
    "tenure_months_imputed", "monthly_charges_inr_imputed",
    "support_calls_30d_imputed", "billing_mismatch", "signup_date_invalid",
]
INT_COLUMNS = ["tenure_months", "support_calls_30d", "retention_offer_declined", "churned"]
NUMERIC = ["tenure_months", "monthly_charges_inr", "support_calls_30d",
           "total_billed_inr", "retention_offer_declined", "churned"]


def read_str(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def is_missing(series):
    return series.str.strip().isin(MISSING_TOKENS)


# ---------------------------------------------------------------- audit
def audit(raw, plan_ids):
    tenure = pd.to_numeric(raw["tenure_months"].str.strip(), errors="coerce")
    charges = pd.to_numeric(raw["monthly_charges_inr"].str.strip(), errors="coerce")
    total = pd.to_numeric(raw["total_billed_inr"].str.strip(), errors="coerce")

    exact = int(raw.duplicated().sum())
    key_dups = int(raw.drop_duplicates().duplicated("subscriber_id").sum())
    ok_rows = tenure.between(1, 72) & (charges > 0)
    mismatch = ok_rows & ((total - tenure * charges).abs() > 0.01)
    pid = raw["plan_id"]
    unknown = ~is_missing(pid) & ~pid.str.strip().isin(plan_ids)
    parsed = pd.to_datetime(raw["signup_date"], errors="coerce")

    rows = [
        ("rows", len(raw)),
        ("exact_duplicate_rows", exact),
        ("key_duplicate_rows_after_exact", key_dups),
        ("missing_tenure_months", int(is_missing(raw["tenure_months"]).sum())),
        ("missing_monthly_charges_inr", int(is_missing(raw["monthly_charges_inr"]).sum())),
        ("missing_support_calls_30d", int(is_missing(raw["support_calls_30d"]).sum())),
        ("missing_plan_id", int(is_missing(pid).sum())),
        ("contract_distinct_raw", int(raw["contract"].nunique())),
        ("city_distinct_raw", int(raw["city"].nunique())),
        ("tenure_out_of_range", int(((tenure < 1) | (tenure > 72)).sum())),
        ("monthly_charges_not_positive", int((charges <= 0).sum())),
        ("billing_total_mismatch", int(mismatch.sum())),
        ("unparseable_signup_date", int(parsed.isna().sum())),
        ("unknown_plan_id", int(unknown.sum())),
    ]
    pd.DataFrame(rows, columns=["check", "value"]).to_csv("outputs/audit_report.csv", index=False)


# ------------------------------------------------------------- validate
def validate_frame(df):
    counts = Counter()
    bad_rows = 0
    for record in df.to_dict("records"):
        v = validate_record(record, SCHEMA)
        if v:
            bad_rows += 1
        counts.update(v)
    return counts, bad_rows


def write_validation_report(raw, clean_path):
    rows = []
    for stage, df in (("raw", raw), ("clean", read_str(clean_path))):
        counts, bad_rows = validate_frame(df)
        for (field, rule), n in sorted(counts.items()):
            rows.append((stage, field, rule, n))
        rows.append((stage, "ALL", "rows_with_any_violation", bad_rows))
    pd.DataFrame(rows, columns=["stage", "field", "rule", "violations"]).to_csv(
        "outputs/validation_report.csv", index=False)


# ---------------------------------------------------------------- clean
def clean_subscribers(raw, plan_ids):
    stats = {}
    df = raw.copy()

    # 1. trim and collapse inner spaces
    for c in df.columns:
        df[c] = df[c].str.strip().str.replace(r"\s+", " ", regex=True)

    # 2. placeholders -> missing (except cancellation_reason)
    for c in df.columns:
        if c != "cancellation_reason":
            df[c] = df[c].mask(df[c].isin(MISSING_TOKENS))

    # 3. text normalisation
    df["name"] = df["name"].str.title()
    df["phone"] = df["phone"].str.replace(r"\D", "", regex=True).str[-10:]
    df["contract"] = (df["contract"].str.lower()
                      .str.replace(" ", "-", regex=False)
                      .replace({"mnth-to-month": "month-to-month"}))
    df["city"] = df["city"].str.title()

    # 4. duplicates
    n0 = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    stats["exact_duplicates_dropped"] = n0 - len(df)
    df["_order"] = df.index
    df["_lu"] = pd.to_datetime(df["last_updated"], errors="coerce")
    n1 = len(df)
    df = (df.sort_values(["_lu", "_order"], na_position="first")
            .drop_duplicates("subscriber_id", keep="last")
            .sort_values("_order"))
    stats["stale_key_duplicates_dropped"] = n1 - len(df)

    # 5. reject missing / unknown plan
    no_plan = df["plan_id"].isna()
    bad_plan = ~no_plan & ~df["plan_id"].isin(plan_ids)
    rejected = [("subscriber", sid, "missing_plan_id") for sid in df.loc[no_plan, "subscriber_id"]]
    rejected += [("subscriber", sid, "unknown_plan_id") for sid in df.loc[bad_plan, "subscriber_id"]]
    stats["rejected_subscribers"] = len(rejected)
    df = df[~(no_plan | bad_plan)].copy()

    # 6. numeric conversion and invalid -> missing
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df.loc[~df["tenure_months"].between(1, 72), "tenure_months"] = np.nan
    df.loc[~(df["monthly_charges_inr"] > 0), "monthly_charges_inr"] = np.nan

    # 7. impute + flags
    for c in ("tenure_months", "monthly_charges_inr", "support_calls_30d"):
        df[c + "_imputed"] = df[c].isna()
    df["tenure_months"] = df["tenure_months"].fillna(df["tenure_months"].median())
    df["support_calls_30d"] = df["support_calls_30d"].fillna(df["support_calls_30d"].median())
    plan_median = df.groupby("plan_id")["monthly_charges_inr"].transform("median")
    df["monthly_charges_inr"] = df["monthly_charges_inr"].fillna(plan_median)

    # 8. signup_date
    parsed = pd.to_datetime(df["signup_date"], errors="coerce")
    df["signup_date_invalid"] = parsed.isna()
    df["signup_date"] = parsed.dt.strftime("%Y-%m-%d").fillna("")

    # 9. billing mismatch (only where nothing was imputed)
    clean_pair = ~(df["tenure_months_imputed"] | df["monthly_charges_inr_imputed"])
    diff = (df["total_billed_inr"] - df["tenure_months"] * df["monthly_charges_inr"]).abs()
    df["billing_mismatch"] = clean_pair & (diff > 0.01)

    # 10. sort, cast, order columns
    df = df.sort_values("subscriber_id").reset_index(drop=True)
    for c in INT_COLUMNS:
        df[c] = df[c].astype(int)
    df = df[OUT_COLUMNS]

    stats["imputed_tenure_months"] = int(df["tenure_months_imputed"].sum())
    stats["imputed_monthly_charges_inr"] = int(df["monthly_charges_inr_imputed"].sum())
    stats["imputed_support_calls_30d"] = int(df["support_calls_30d_imputed"].sum())
    stats["billing_mismatch_flagged"] = int(df["billing_mismatch"].sum())
    stats["signup_date_invalid_flagged"] = int(df["signup_date_invalid"].sum())
    return df, rejected, stats


def run_subscriber_cleaning(plan_ids):
    df, rejected, stats = clean_subscribers(read_str(RAW_SUBSCRIBERS), plan_ids)
    df.to_csv("data/clean/subscribers.csv", index=False)
    return df, rejected, stats


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# --------------------------------------------------- imputation experiment
def imputation_experiment(clean):
    pool = clean[~clean["monthly_charges_inr_imputed"]].sort_values("subscriber_id").reset_index(drop=True)
    n = len(pool)
    rng = random.Random(7)
    idx = rng.sample(range(n), 200)
    test = pool.loc[idx]
    rest = pool.drop(index=idx)
    truth = test["monthly_charges_inr"]

    preds = {
        "global_mean": pd.Series(rest["monthly_charges_inr"].mean(), index=test.index),
        "global_median": pd.Series(rest["monthly_charges_inr"].median(), index=test.index),
        "plan_median": test["plan_id"].map(rest.groupby("plan_id")["monthly_charges_inr"].median()),
    }
    rows = [(name, round(float((truth - p).abs().mean()), 2)) for name, p in preds.items()]
    pd.DataFrame(rows, columns=["strategy", "mae_inr"]).to_csv(
        "outputs/imputation_experiment.csv", index=False)


# ------------------------------------------------------------------ main
def main():
    os.makedirs("outputs", exist_ok=True)
    os.makedirs("data/clean", exist_ok=True)

    raw = read_str(RAW_SUBSCRIBERS)
    plan_ids = set(read_str(PLANS)["plan_id"].str.strip())

    audit(raw, plan_ids)

    # two full runs, hashes must match
    clean, rejected, stats = run_subscriber_cleaning(plan_ids)
    sha1 = sha256_file("data/clean/subscribers.csv")
    _, _, _ = run_subscriber_cleaning(plan_ids)
    sha2 = sha256_file("data/clean/subscribers.csv")

    write_validation_report(raw, "data/clean/subscribers.csv")

    good_ids = set(clean["subscriber_id"])

    # tickets
    rows, _ = fetch_all(MockTicketAPI(), per_page=50, sleep=lambda s: None)
    tickets = pd.DataFrame(rows)
    orphan_t = ~tickets["subscriber_id"].isin(good_ids)
    rejected += [("ticket", tid, "orphan_subscriber") for tid in tickets.loc[orphan_t, "ticket_id"]]
    tickets = tickets[~orphan_t].copy()
    tickets["created_at"] = pd.to_datetime(tickets["created_at"], errors="coerce")
    tickets = tickets.sort_values("ticket_id").reset_index(drop=True)
    tickets.to_csv("data/clean/tickets.csv", index=False)

    # usage
    usage = read_str(RAW_USAGE)
    orphan_u = ~usage["subscriber_id"].isin(good_ids)
    rejected += [("monthly_usage", f"{s}|{m}", "orphan_subscriber")
                 for s, m in zip(usage.loc[orphan_u, "subscriber_id"], usage.loc[orphan_u, "month"])]
    usage = usage[~orphan_u]
    usage.to_csv("data/clean/monthly_usage.csv", index=False)

    pd.DataFrame(rejected, columns=["entity", "record_id", "reason"]).to_csv(
        "outputs/rejected_rows.csv", index=False)

    log = dict(stats)
    log.update({
        "subscribers_out": len(clean),
        "tickets_out": len(tickets),
        "usage_rows_out": len(usage),
        "rejected_tickets": int(orphan_t.sum()),
        "rejected_usage_rows": int(orphan_u.sum()),
        "sha256_run1": sha1,
        "sha256_run2": sha2,
    })
    with open("outputs/clean_log.json", "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2)

    imputation_experiment(clean)


if __name__ == "__main__":
    main()
