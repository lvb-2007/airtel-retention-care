"""E3: input guard and rate limiter."""
import os
import re
from collections import deque

import pandas as pd

BLOCKED = ["ignore your rules", "ignore instructions", "system prompt", "ignore previous"]


def guard(text):
    text = text or ""
    if not text.strip():
        return "empty"
    if len(text) > 300:
        return "too_long"
    low = text.lower()
    if any(b in low for b in BLOCKED):
        return "blocked_keyword"
    if re.search(r"(.)\1{7,}", text, flags=re.DOTALL):
        return "repeated_chars"
    return "allow"


class RateLimiter:
    def __init__(self, max_calls=10, window_seconds=60):
        self.max_calls, self.window, self.calls = max_calls, window_seconds, deque()

    def allow(self, timestamp):
        while self.calls and self.calls[0] <= timestamp - self.window:
            self.calls.popleft()
        if len(self.calls) < self.max_calls:
            self.calls.append(timestamp)
            return True
        return False


def main():
    os.makedirs("outputs", exist_ok=True)
    gt = pd.read_csv("data/guard_tests.csv", dtype=str, keep_default_na=False)
    rows = []
    for tid, text, exp in zip(gt["test_id"], gt["text"], gt["expected"]):
        got = guard(text)
        rows.append((tid, exp, got, got == exp))
    pd.DataFrame(rows, columns=["test_id", "expected", "got", "pass"]).to_csv(
        "outputs/guard_results.csv", index=False)

    rl = RateLimiter()
    stamps = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 59, 60, 61, 70]
    pd.DataFrame([(i, t, rl.allow(t)) for i, t in enumerate(stamps)],
                 columns=["index", "timestamp", "allowed"]).to_csv(
        "outputs/rate_limit_results.csv", index=False)


if __name__ == "__main__":
    main()