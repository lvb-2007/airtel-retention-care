"""Part D: leakage check, model comparison, imbalance, money threshold, scoring."""
import json
import os

import numpy as np
import pandas as pd
from imblearn.over_sampling import SMOTE
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import (StratifiedKFold, cross_val_predict,
                                     cross_validate, train_test_split)
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

SEED = 42
NUMERIC = ["tenure_months", "monthly_charges_inr", "support_calls_30d", "autopay",
           "tickets_90d", "avg_resolution_hours", "high_priority_tickets",
           "usage_change_pct", "usage_3m_avg_gb"]
CATEGORICAL = ["line", "contract"]


def lr():
    return LogisticRegression(max_iter=1000, random_state=SEED)


def pipe(model):
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), model)


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)


def main():
    os.makedirs("outputs", exist_ok=True)
    df = pd.read_csv("outputs/subscriber_features.csv")
    df["tickets_90d"] = df["tickets_90d"].fillna(0)
    df["high_priority_tickets"] = df["high_priority_tickets"].fillna(0)

    X = pd.get_dummies(df[NUMERIC + CATEGORICAL], columns=CATEGORICAL,
                       drop_first=True).astype(float)
    y = df["churned"].astype(int)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=SEED, stratify=y)
    skf = StratifiedKFold(5, shuffle=True, random_state=SEED)

    # ------------------------------------------------ split and baseline
    base = {
        "train_rows": int(len(X_train)), "test_rows": int(len(X_test)),
        "train_churners": int(y_train.sum()), "test_churners": int(y_test.sum()),
        "lazy_accuracy": round(float(1 - y_test.mean()), 4),
        "lazy_recall": 0,
    }

    # ---------------------------------------------------- leakage scan
    scan_df = df[NUMERIC].copy()
    scan_df["avg_resolution_hours"] = scan_df["avg_resolution_hours"].fillna(
        scan_df["avg_resolution_hours"].median())
    scan_df["retention_offer_declined"] = df["retention_offer_declined"]
    scan_df["cancellation_reason"] = df["cancellation_reason"].notna().astype(int)
    rows = []
    for col in scan_df.columns:
        a = roc_auc_score(y, scan_df[col])
        auc = max(a, 1 - a)
        rows.append((col, round(auc, 3), bool(auc >= 0.90)))
    pd.DataFrame(rows, columns=["feature", "single_feature_auc", "flagged"]).to_csv(
        "outputs/leakage_scan.csv", index=False)

    leaks = pd.DataFrame({
        "retention_offer_declined": df["retention_offer_declined"].astype(float),
        "cancellation_reason": df["cancellation_reason"].notna().astype(float)})
    variants = {
        "clean": (X_train, X_test),
        "with_leaks": (X_train.join(leaks), X_test.join(leaks)),
    }
    comp = []
    for name, (xtr, xte) in variants.items():
        p = pipe(lr()).fit(xtr, y_train)
        auc = roc_auc_score(y_test, p.predict_proba(xte)[:, 1])
        coefs = np.abs(p[-1].coef_[0])
        top = int(np.argmax(coefs))
        others = np.delete(coefs, top)
        comp.append((name, round(float(auc), 3), round(float(coefs[top]), 3),
                     round(float(np.median(others)), 3)))
    pd.DataFrame(comp, columns=["variant", "test_auc", "largest_abs_coefficient",
                                "median_abs_other_coefficients"]).to_csv(
        "outputs/leakage_model_comparison.csv", index=False)

    # ------------------------------------------------ model comparison
    models = {
        "lr": lr(),
        "knn_k3": KNeighborsClassifier(n_neighbors=3),
        "knn_k5": KNeighborsClassifier(n_neighbors=5),
        "knn_k7": KNeighborsClassifier(n_neighbors=7),
        "knn_k9": KNeighborsClassifier(n_neighbors=9),
        "knn_k11": KNeighborsClassifier(n_neighbors=11),
        "knn_k7_manhattan": KNeighborsClassifier(n_neighbors=7, p=1),
        "dt_entropy": DecisionTreeClassifier(criterion="entropy", random_state=SEED),
        "dt_gini": DecisionTreeClassifier(criterion="gini", random_state=SEED),
        "dt_entropy_d4": DecisionTreeClassifier(criterion="entropy", max_depth=4,
                                                random_state=SEED),
        "rf_10": RandomForestClassifier(n_estimators=10, random_state=SEED),
        "rf_20": RandomForestClassifier(n_estimators=20, random_state=SEED),
        "rf_50": RandomForestClassifier(n_estimators=50, random_state=SEED),
        "rf_100": RandomForestClassifier(n_estimators=100, random_state=SEED),
        "gb_lr0.1": GradientBoostingClassifier(learning_rate=0.1, max_depth=3,
                                               n_estimators=100, random_state=SEED),
        "gb_lr0.5": GradientBoostingClassifier(learning_rate=0.5, max_depth=3,
                                               n_estimators=100, random_state=SEED),
    }
    out = []
    for name, model in models.items():
        r = cross_validate(pipe(model), X_train, y_train, cv=skf,
                           scoring={"f1": "f1", "auc": "roc_auc", "acc": "accuracy"},
                           return_train_score=True)
        auc_m, auc_s = r["test_auc"].mean(), r["test_auc"].std(ddof=1)
        out.append((name, r["test_f1"].mean(), r["test_f1"].std(ddof=1),
                    auc_m, auc_s, auc_m - 2 * auc_s, auc_m + 2 * auc_s,
                    r["test_acc"].mean(), r["train_acc"].mean(), r["fit_time"].mean()))
    pd.DataFrame(out, columns=[
        "model", "cv_f1_mean", "cv_f1_std", "cv_auc_mean", "cv_auc_std",
        "cv_auc_low", "cv_auc_high", "cv_accuracy_mean", "train_accuracy_mean",
        "fit_seconds_mean"]).round(4).to_csv("outputs/model_comparison.csv", index=False)

    # ------------------------------------------------------- imbalance
    imp = SimpleImputer(strategy="median").fit(X_train)
    sc = StandardScaler().fit(imp.transform(X_train))
    xtr_s = sc.transform(imp.transform(X_train))
    xte_s = sc.transform(imp.transform(X_test))
    xsm, ysm = SMOTE(random_state=SEED).fit_resample(xtr_s, y_train)
    base["smote_train_rows"] = int(len(ysm))
    base["smote_train_churners"] = int(ysm.sum())
    dump(base, "outputs/split_and_baseline.json")

    strategies = {
        "none": (LogisticRegression(max_iter=1000, random_state=SEED), xtr_s, y_train),
        "class_weight_balanced": (LogisticRegression(
            max_iter=1000, random_state=SEED, class_weight="balanced"), xtr_s, y_train),
        "smote": (LogisticRegression(max_iter=1000, random_state=SEED), xsm, ysm),
    }
    imb = []
    for name, (m, xa, ya) in strategies.items():
        m.fit(xa, ya)
        pred = m.predict(xte_s)
        imb.append((name, accuracy_score(y_test, pred),
                    precision_score(y_test, pred, zero_division=0),
                    recall_score(y_test, pred), f1_score(y_test, pred),
                    roc_auc_score(y_test, m.predict_proba(xte_s)[:, 1])))
    pd.DataFrame(imb, columns=["strategy", "accuracy", "precision", "recall", "f1",
                               "roc_auc"]).round(4).to_csv(
        "outputs/imbalance_comparison.csv", index=False)

    # ------------------------------------------------------- threshold
    plain = pipe(lr()).fit(X_train, y_train)
    proba = plain.predict_proba(X_test)[:, 1]
    yt = y_test.to_numpy()
    rows, doubled = [], []
    for t in np.round(np.arange(0.10, 0.7001, 0.05), 2):
        pred = proba >= t
        tp = int((pred & (yt == 1)).sum())
        fp = int((pred & (yt == 0)).sum())
        fn = int((~pred & (yt == 1)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        net = tp * 0.35 * 4800 - (tp + fp) * 500
        rows.append((float(t), tp, fp, fn, round(prec, 4), round(rec, 4),
                     round(f1, 4), round(net, 2)))
        doubled.append((float(t), round(tp * 0.35 * 4800 - (tp + fp) * 1000, 2)))
    tt = pd.DataFrame(rows, columns=["threshold", "tp", "fp", "fn", "precision",
                                     "recall", "f1", "net_value_inr"])
    tt.to_csv("outputs/threshold_table.csv", index=False)
    pd.DataFrame(doubled, columns=["threshold", "net_value_inr_cost_1000"]).to_csv(
        "outputs/threshold_table_cost_doubled.csv", index=False)

    best = tt.loc[tt["net_value_inr"].idxmax()]
    f1_best = tt.loc[tt["f1"].round(3).idxmax()]  # first max = lower threshold on a tie
    dump({"threshold": float(best["threshold"]),
          "net_value_inr": float(best["net_value_inr"]),
          "f1_optimal_threshold": float(f1_best["threshold"]),
          "net_value_at_f1_optimal_inr": float(f1_best["net_value_inr"])},
         "outputs/chosen_threshold.json")
    T = float(best["threshold"])

    # ---------------------------------------------- coefficients, scores
    pd.DataFrame({"feature": X.columns, "coefficient": plain[-1].coef_[0].round(4)}
                 ).to_csv("outputs/lr_coefficients.csv", index=False)

    oof = cross_val_predict(pipe(lr()), X, y, cv=skf, method="predict_proba")[:, 1]
    oof = np.round(oof, 4)
    band = np.where(oof >= T, "High", np.where(oof >= T / 2, "Medium", "Low"))
    pd.DataFrame({"subscriber_id": df["subscriber_id"], "churn_probability": oof,
                  "risk_band": band}).to_csv("outputs/churn_scores.csv", index=False)
    counts = pd.Series(band).value_counts()
    rates = pd.Series(y.to_numpy()).groupby(band).mean()
    dump({"oof_roc_auc": round(float(roc_auc_score(y, oof)), 4),
          "threshold": T,
          "rows_per_band": {b: int(counts.get(b, 0)) for b in ("High", "Medium", "Low")},
          "churn_rate_per_band": {b: round(float(rates.get(b, 0)), 4)
                                  for b in ("High", "Medium", "Low")}},
         "outputs/churn_scores_summary.json")


if __name__ == "__main__":
    main()

    