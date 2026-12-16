"""Part A: ingest tickets from the paginated API with retry, backoff and dedupe."""
import json
import os
import time

import requests

from mock_api import MockTicketAPI

MAX_FAILURES = 5


def fetch_all(api, per_page=50, sleep=time.sleep):
    token = os.environ.get("CARE_API_TOKEN", "demo-key")
    headers = {"Authorization": f"Bearer {token}"}

    stats = {
        "raw_rows_fetched": 0,
        "unique_tickets": 0,
        "duplicates_removed": 0,
        "api_calls": 0,
        "pages_with_data": 0,
        "rate_limited_429": 0,
        "timeouts": 0,
        "simulated_wait_seconds": 0,
    }

    all_rows = []
    page = 1
    failures = 0  # consecutive failures on the current page

    while True:
        stats["api_calls"] += 1
        try:
            resp = api.get(page=page, per_page=per_page, headers=headers)
        except requests.exceptions.Timeout:
            failures += 1
            stats["timeouts"] += 1
            if failures >= MAX_FAILURES:
                raise RuntimeError(f"Page {page}: too many consecutive timeouts")
            wait = 2 ** (failures - 1)  # 1, 2, 4, ...
            sleep(wait)
            stats["simulated_wait_seconds"] += wait
            continue

        if resp.status_code == 429:
            failures += 1
            stats["rate_limited_429"] += 1
            if failures >= MAX_FAILURES:
                raise RuntimeError(f"Page {page}: too many consecutive 429 responses")
            if "Retry-After" in resp.headers:
                wait = int(resp.headers.get("Retry-After", 1))
            else:
                wait = 2 ** (failures - 1)
            sleep(wait)
            stats["simulated_wait_seconds"] += wait
            continue

        if resp.status_code in (400, 401):
            raise RuntimeError(f"Request failed with status {resp.status_code}")
        if not resp.ok:
            raise RuntimeError(f"Unexpected status {resp.status_code}")

        # success
        failures = 0
        data = resp.json()
        if not data:  # empty page means we are done
            break
        stats["pages_with_data"] += 1
        all_rows.extend(data)
        page += 1

    # dedupe by ticket_id, keep first occurrence, preserve order
    seen = set()
    rows = []
    for row in all_rows:
        tid = row["ticket_id"]
        if tid in seen:
            continue
        seen.add(tid)
        rows.append(row)

    stats["raw_rows_fetched"] = len(all_rows)
    stats["unique_tickets"] = len(rows)
    stats["duplicates_removed"] = len(all_rows) - len(rows)
    return rows, stats


def main():
    os.makedirs("outputs", exist_ok=True)

    # main batch, no real sleeping
    rows, stats = fetch_all(MockTicketAPI(), per_page=50, sleep=lambda s: None)

    # one call with no auth header, recorded once and never retried
    bad = MockTicketAPI().get(page=1, per_page=50)
    stats["auth_failure_status"] = bad.status_code
    stats["auth_failure_retried"] = False

    with open("outputs/ingest_report.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)


if __name__ == "__main__":
    main()
    