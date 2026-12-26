"""Part C chart contract: each function returns a Figure and saves nothing."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

METROS = ["Bengaluru", "Delhi", "Hyderabad", "Mumbai"]


def _closed(tickets):
    t = tickets.copy()
    if "city" not in t.columns:
        subs = pd.read_csv("data/clean/subscribers.csv", usecols=["subscriber_id", "city"])
        t = t.merge(subs, on="subscriber_id", how="left")
    return t[t["resolution_hours"].notna()]


def chart_city_bar(tickets):
    t = _closed(tickets)
    means = t[t["city"].isin(METROS)].groupby("city")["resolution_hours"].mean().reindex(METROS)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(means.index, means.values, color="#4c78a8")
    ax.set_ylim(bottom=0)
    ax.set_ylabel("Mean resolution time (hours)")
    ax.set_title(f"{means.idxmax()} is slowest at {means.max():.1f} hours on average")
    for i, val in enumerate(means.values):
        ax.text(i, val, f"{val:.1f}", ha="center", va="bottom")
    fig.tight_layout()
    return fig


def chart_resolution_hist(tickets):
    t = _closed(tickets)
    x = t["resolution_hours"].astype(float)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist(x, bins=30, color="#4c78a8", edgecolor="white")
    ax.axvline(x.median(), color="#e45756", linestyle="--")
    ax.set_xlabel("Resolution time (hours)")
    ax.set_ylabel("Tickets")
    ax.set_title(f"Median ticket takes {x.median():.1f} hours, but the tail reaches {x.max():.0f}")
    fig.tight_layout()
    return fig


def chart_corr_heatmap(features):
    corr = features.select_dtypes(include="number").corr()
    off = corr.where(~np.eye(len(corr), dtype=bool)).abs()
    top = off.max().max()
    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(corr.values, cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)))
    ax.set_yticks(range(len(corr)))
    ax.set_xticklabels(corr.columns, rotation=60, ha="right")
    ax.set_yticklabels(corr.columns)
    fig.colorbar(im, ax=ax)
    ax.set_title(f"Strongest correlation between two features is {top:.2f}")
    fig.tight_layout()
    return fig