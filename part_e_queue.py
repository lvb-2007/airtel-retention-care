"""E5: urgency-only vs risk-aware call queue."""
import json

import pandas as pd

URG = {"urgent": 0, "normal": 1, "low": 2}
BAND = {"High": 0, "Medium": 1, "Low": 2}


def rate(queue, churned):
    ids = queue["subscriber_id"].unique()
    return len(ids), float(churned.loc[ids].mean())


def main():
    ex = pd.read_csv("outputs/extraction_results.csv")
    ex = ex[ex["status"] == "accepted"]
    t = pd.read_csv("data/clean/tickets.csv", usecols=["ticket_id", "subscriber_id", "created_at"])
    sc = pd.read_csv("outputs/churn_scores.csv")
    feat = pd.read_csv("outputs/subscriber_features.csv", usecols=["subscriber_id", "churned"])
    churned = feat.set_index("subscriber_id")["churned"]

    d = ex.merge(t, on="ticket_id").merge(sc, on="subscriber_id")
    d["u"] = d["urgency"].map(URG)
    d["b"] = d["risk_band"].map(BAND)
    d["ts"] = pd.to_datetime(d["created_at"])

    uo = d.sort_values(["u", "ts", "ticket_id"]).head(25)
    ra = d.sort_values(["u", "b", "ts", "ticket_id"]).head(25)

    n_u, r_u = rate(uo, churned)
    n_r, r_r = rate(ra, churned)
    base = float(churned.mean())
    ra[["ticket_id", "subscriber_id", "urgency", "issue_type", "risk_band",
        "churn_probability"]].to_csv("outputs/priority_queue.csv", index=False)
    with open("outputs/queue_evaluation.json", "w") as f:
        json.dump({"base_churn_rate": round(base, 4),
                   "urgency_only_distinct_subscribers": n_u,
                   "urgency_only_churn_rate": round(r_u, 4),
                   "risk_aware_distinct_subscribers": n_r,
                   "risk_aware_churn_rate": round(r_r, 4),
                   "risk_aware_lift": round(r_r / base, 2),
                   "urgency_only_low_band_tickets": int((uo["risk_band"] == "Low").sum())},
                  f, indent=2)


if __name__ == "__main__":
    main()
    