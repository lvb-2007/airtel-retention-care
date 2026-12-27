"""E1: validated extraction with retry and feedback."""
import json
import os

import pandas as pd

from contract import build_prompt, check, clean_for_prompt, parse
from mock_llm import mock_extract

CATEGORY_MAP = {"billing": "billing", "router": "technical", "roaming": "technical",
                "sim": "technical", "cancellation": "cancellation", "other": "other"}


def extract(ticket_id, text, max_attempts):
    feedback, reason, calls, chars = "", "", 0, 0
    for attempt in range(1, max_attempts + 1):
        prompt = build_prompt(text, feedback)
        chars += len(prompt)
        calls += 1
        raw = mock_extract(prompt, ticket_id, attempt)
        try:
            result = parse(raw)
            problems = check(result)
            if not problems:
                return {"status": "accepted", "attempts": calls, "reason": "",
                        "result": result, "chars": chars}
            reason, detail = "validation", "; ".join(problems)
        except ValueError as e:
            reason, detail = "parse", str(e)
        feedback = ("Your previous response was invalid: " + detail).replace("\n", " ")
    return {"status": "rejected", "attempts": calls, "reason": reason,
            "result": None, "chars": chars}


def main():
    os.makedirs("outputs", exist_ok=True)
    t = pd.read_csv("data/clean/tickets.csv").sort_values("ticket_id").head(300)
    raw_texts = t["text"].astype(str).tolist()
    texts = [clean_for_prompt(x) for x in raw_texts]
    ids = t["ticket_id"].tolist()
    cats = t["category"].astype(str).str.lower().tolist()

    before, after = sum(len(x) for x in raw_texts), sum(len(x) for x in texts)
    with open("outputs/prompt_cleaning.json", "w") as f:
        json.dump({"chars_before": before, "chars_after": after,
                   "reduction_pct": round(100 * (before - after) / before, 2)}, f, indent=2)

    trade = []
    for m in (1, 2, 3):
        runs = [extract(i, x, m) for i, x in zip(ids, texts)]
        acc = sum(r["status"] == "accepted" for r in runs)
        trade.append((m, acc, 300 - acc, round(sum(r["attempts"] for r in runs) / 300, 4),
                      sum(r["chars"] for r in runs)))
        if m == 2:
            rows, agree = [], 0
            for tid, cat, r in zip(ids, cats, runs):
                ok = r["status"] == "accepted"
                it = r["result"]["issue_type"] if ok else ""
                rows.append((tid, r["status"], r["attempts"], "" if ok else r["reason"],
                             it, r["result"]["urgency"] if ok else ""))
                agree += ok and it == CATEGORY_MAP.get(cat, "other")
            pd.DataFrame(rows, columns=["ticket_id", "status", "attempts", "failure_reason",
                                        "issue_type", "urgency"]).to_csv(
                "outputs/extraction_results.csv", index=False)
            with open("outputs/extraction_quality.json", "w") as f:
                json.dump({"accepted": acc, "issue_type_agreement": round(agree / acc, 4)}, f, indent=2)
    pd.DataFrame(trade, columns=["max_attempts", "accepted", "rejected", "mean_attempts",
                                 "prompt_chars"]).to_csv("outputs/extraction_tradeoff.csv", index=False)


if __name__ == "__main__":
    main()
    