"""Part B: build data/care.db, load the clean files, prove the constraints work."""
import os
import sqlite3

import pandas as pd

DB = "data/care.db"
SOURCES = [
    ("plans", "data/plans.csv"),
    ("agents", "data/agents.csv"),
    ("subscribers", "data/clean/subscribers.csv"),
    ("tickets", "data/clean/tickets.csv"),
    ("monthly_usage", "data/clean/monthly_usage.csv"),
]


def connect():
    con = sqlite3.connect(DB)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def load(con, table, path):
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    if table == "subscribers":
        df["autopay"] = df["autopay"].map({"Yes": 1, "No": 0})
    use = [c for c in cols if c in df.columns]
    missing = [c for c in cols if c not in df.columns and c != "country"]
    extra = [c for c in df.columns if c not in cols]
    if missing:
        raise SystemExit(f"{table}: columns missing in {path}: {missing}")
    if extra:
        print(f"{table}: ignoring CSV columns not in schema: {extra}")
    data = df[use].astype(object).where(df[use].notna(), None)
    marks = ",".join("?" * len(use))
    con.executemany(
        f"INSERT INTO {table} ({','.join(use)}) VALUES ({marks})",
        list(data.itertuples(index=False, name=None)),
    )


SUB_SQL = (
    "INSERT INTO subscribers (subscriber_id, name, phone, city, plan_id, contract, "
    "tenure_months, monthly_charges_inr, support_calls_30d, autopay, signup_date, "
    "cancellation_reason, retention_offer_declined, churned) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
)


def sub(**kw):
    row = dict(subscriber_id="S9001", name="Test User", phone="0000000001",
               city="Delhi", plan_id="P01", contract="month-to-month",
               tenure_months=12, monthly_charges_inr=500.0, support_calls_30d=2,
               autopay=1, signup_date="2026-01-01", cancellation_reason=None,
               retention_offer_declined=0, churned=0)
    row.update(kw)
    return tuple(row.values())


def attempt(con, name, sql, params):
    try:
        con.execute(sql, params)
        result = (name, "false", "")
    except sqlite3.IntegrityError as e:
        result = (name, "true", str(e))
    con.rollback()
    return result


def constraint_tests(con):
    phone = con.execute("SELECT phone FROM subscribers LIMIT 1").fetchone()[0]
    agent = con.execute("SELECT agent_id FROM agents LIMIT 1").fetchone()[0]
    ticket_sql = ("INSERT INTO tickets (ticket_id, subscriber_id, agent_id, created_at, "
                  "category, priority, resolution_hours) VALUES (?,?,?,?,?,?,?)")
    rows = [
        attempt(con, "fk_unknown_plan", SUB_SQL, sub(plan_id="P99")),
        attempt(con, "pk_duplicate", SUB_SQL, sub(subscriber_id="S0001")),
        attempt(con, "unique_phone", SUB_SQL, sub(subscriber_id="S9002", phone=phone)),
        attempt(con, "not_null_name", SUB_SQL, sub(name=None)),
        attempt(con, "fk_unknown_subscriber", ticket_sql,
                ("T99999", "S9999", agent, "2026-01-01 00:00:00", "Billing", "Low", None)),
    ]
    # defaults: leave out country and support_calls_30d
    con.execute(
        "INSERT INTO subscribers (subscriber_id, name, phone, city, plan_id, contract, "
        "tenure_months, monthly_charges_inr, autopay, retention_offer_declined, churned) "
        "VALUES ('S9003','Default Test','0000000002','Delhi','P01','month-to-month',"
        "12, 500.0, 1, 0, 0)"
    )
    c, s = con.execute(
        "SELECT country, support_calls_30d FROM subscribers WHERE subscriber_id='S9003'"
    ).fetchone()
    con.rollback()
    rows.append(("defaults", "false", f"country={c};support_calls_30d={s}"))
    return rows


def main():
    os.makedirs("outputs", exist_ok=True)
    if os.path.exists(DB):
        os.remove(DB)
    con = connect()
    con.executescript(open("schema.sql", encoding="utf-8").read())
    for table, path in SOURCES:
        load(con, table, path)
    con.commit()

    tests = constraint_tests(con)
    pd.DataFrame(tests, columns=["test", "raised", "message"]).to_csv(
        "outputs/constraint_tests.csv", index=False)

    counts = [(t, con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
              for t, _ in SOURCES]
    pd.DataFrame(counts, columns=["table", "rows"]).to_csv(
        "outputs/db_counts.csv", index=False)
    con.close()


if __name__ == "__main__":
    main()
    