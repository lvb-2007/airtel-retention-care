# Airtel Churn and Care Capstone

A churn model for Airtel subscribers and a grounded care assistant, built on synthetic data.

## How to run

Requires Python 3.12 or newer.

```bash
# 1. Set up the environment
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Generate the synthetic dataset (writes 8 files into data/)
python generate_data.py

# 3. Part A: ingest tickets, then audit, validate and clean
python part_a_ingest.py
python part_a_clean.py
```

The API token is read from the `CARE_API_TOKEN` environment variable and falls back to the public `demo-key`. No real key or `.env` file is committed.

## Part A: Ingest, Validate and Clean

### Files

| File | Purpose |
|---|---|
| `part_a_ingest.py` | Paginated ticket fetch with 429 and timeout retries, exponential backoff and dedupe by `ticket_id` |
| `schema_check.py` | `SCHEMA` and `validate_record`, with no normalisation |
| `part_a_clean.py` | Audit, validation report, cleaning, imputation experiment |

### Outputs

| File | Contents |
|---|---|
| `outputs/ingest_report.json` | Ingest statistics (3594 rows fetched, 3582 unique, 83 API calls) |
| `outputs/audit_report.csv` | The 14 audit checks on the raw subscribers |
| `outputs/validation_report.csv` | Schema violations before and after cleaning |
| `outputs/clean_log.json` | Cleaning counts and the two matching SHA-256 hashes |
| `outputs/rejected_rows.csv` | Rejected subscribers, tickets and usage rows |
| `outputs/imputation_experiment.csv` | MAE of three imputation strategies |
| `data/clean/` | Cleaned subscribers, tickets and monthly usage |

### A-1. Which audit findings would distort a churn model most?

The three most damaging findings are duplicates, missing or invalid tenure, and fragmented contract labels. The 30 exact duplicates and 20 key duplicates (`exact_duplicate_rows`, `key_duplicate_rows_after_exact`) would count some subscribers twice and could put copies of the same person in both the train and test sets, inflating accuracy. Tenure is one of the strongest churn predictors, and `missing_tenure_months` is 90 with another 6 values out of range (`tenure_out_of_range`), so leaving these unfixed would bias the model. `contract_distinct_raw` is 13 although only 3 contract types exist, so one real group would be split across many categories and its churn signal diluted.

### A-2. Imputation trade-off

I imputed `monthly_charges_inr` with the median within `plan_id`. On 200 hidden charges the mean absolute errors were 50.25 for `plan_median`, 194.38 for `global_mean` and 187.15 for `global_median`. Choosing a global statistic instead would have cost about 137 to 144 rupees per imputed subscriber, because charges depend strongly on the plan. The global median would be the better choice if `plan_id` were unreliable or if some plans had too few rows for a stable median, since a plan-level median from a handful of rows is noisy.


## Part B: Relational Layer and SQL Answers

### B-1. Engine choice and UNION vs UNION ALL

For a nightly job on 100 million rows I would use DuckDB. It is columnar and vectorised, runs window functions like q07 and q08 in parallel, and can spill to disk, whereas SQLite is a single-threaded row store and pandas needs the whole table in memory plus sorted copies. My measured seconds were q07: SQLite 0.0086, pandas 0.0035, DuckDB 0.0035 and q08: SQLite 0.0313, pandas 0.0306, DuckDB 0.0231, but they come from a table of only a few thousand rows, so they mostly show start-up and conversion overhead and say little about 100 million rows. In q05, UNION ALL returns 1,501 and UNION returns 1,261 because the 240 subscribers who raised both a billing and a router ticket appear on both sides (1,501 = 1,261 + 240). UNION removes those repeats and is right when counting distinct people. UNION ALL keeps every row, is cheaper because it skips the de-duplication, and is right when the sides cannot overlap or each row must be kept.

### B-2. What each constraint prevented

- **fk_unknown_plan:** blocks a subscriber on a plan that does not exist (a typo or retired plan). Without it, an inner join to `plans` would silently drop that subscriber and plan-level counts and churn rates would be wrong.
- **pk_duplicate:** blocks loading S0001 twice. Without it, one person would be counted twice, their churn would be double-counted, joins would fan out, and the same subscriber could land in both the train and test sets.
- **unique_phone:** blocks two ids sharing one phone number, which usually means one customer registered twice. Without it, ticket history would be split across ids and the same person could be contacted twice.
- **not_null_name:** blocks a subscriber with no name. Without it, NULLs would flow through string functions and LIKE filters and silently drop rows, and the care assistant could not address the customer.
- **fk_unknown_subscriber:** blocks a ticket for S9999, who does not exist. Without it, ticket totals would exceed what the subscriber table can account for, and those tickets would never reach `tickets_90d` in the feature table.


## Part C: Statistical Evidence

### C-1. The five tests

- **T1 (one-sample t).** H0: mean resolution time is 24 hours. H1: it is not 24. One sample is compared with a fixed promise, so a one-sample test fits. *Decision: reject H0. Tickets take about 26.1 hours on average, and that gap is too large to be chance.*
- **T2 (two-sample t, weekday vs weekend).** H0: equal mean resolution time. H1: the means differ. These are two independent groups of tickets, so a two-sample test is right, not a paired one. *Decision: fail to reject H0. We cannot show that weekend tickets are handled differently.*
- **T3 (paired t, hours before vs after).** H0: the mean difference is 0. H1: it is not 0. The same 30 agents are measured twice, so the data are paired and the test works on each agent's difference. *Decision: reject H0. Agents' resolution hours changed between the two periods, so the change is real.*
- **T4 (one-way ANOVA, four metros).** H0: all four cities have the same mean. H1: at least one differs. There are more than two groups, so running several two-group tests would inflate false alarms. *Decision: reject H0. At least one city is slower, and Hyderabad stands out.*
- **T5 (chi-square independence, city vs channel).** H0: channel mix does not depend on city. H1: it does. Both variables are categories, so we compare a table of counts rather than means. *Decision: reject H0. Customers in different cities use different channels.*

### C-2. Error rates and the cost of more tickets

At a true mean of 24 hours (H0 true) the measured Type I error rate was 0.0685 with 40 tickets and 0.0555 with 160, close to the nominal 5% and nearer to it at the larger size. At a true mean of 28 hours the power (1 minus the Type II error rate) was 0.26 with 40 tickets and 0.8915 with 160. Moving from 40 to 160 tickets per study means reviewing 120 extra tickets per study, a fourfold workload, and it raises the chance of detecting a four-hour slowdown from about one in four to nearly nine in ten.

### C-3. Charts

- **City bar chart.** Audience: care managers deciding where to add staff. Message: Hyderabad is slowest at about 30 hours on average. A bar chart with a zero baseline fits because the viewer compares one mean across a few categories.
- **Resolution histogram.** Audience: the care head who set the quick-resolution promise. Message: the median ticket takes 21.9 hours but a long tail runs far beyond it. A histogram fits because the message is about the shape of one numeric distribution.
- **Correlation heatmap.** Audience: the data science team choosing model features. Message: the strongest pairwise correlation between features is 0.82 . A heatmap fits because it shows every pair at once and highlights redundant features.

### C-4. Choosing an outlier rule

I would send tickets above the IQR 1.5 fence for manual review, which flags 160 tickets, about 4.6% of closed tickets. The stricter IQR 3.0 rule sends only 34 and would miss 126 tickets that are clearly slow, so slow cases would go unreviewed. The looser IQR 1.0 rule sends 254, adding 94 more reviews for tickets that are only moderately slow. The z-score rule at 3 flags 64, because the long tail inflates the standard deviation and hides moderately slow tickets; the IQR rule suits this skewed data better.


## Part D: Churn Model, Leakage Check and Outreach Threshold

### D-1. Leaks

`cancellation_reason` (single-feature AUC 1.000) is only filled in when a subscriber has already cancelled, so it records the outcome itself and does not exist at the moment we would predict. `retention_offer_declined` (AUC 0.923) records the reply to a retention offer, which is only made to a subscriber who is already leaving, so it is decided after the churn signal rather than before it. With both in the model the test AUC rises from about 0.86 to about 1.00 and one coefficient dwarfs all the others, which is the signature of leakage. A single production check that would catch this early is an automatic single-feature AUC scan on every candidate column, alerting at 0.90 or higher, together with a check that each column's value is available before the prediction time.

### D-2. Which model to ship

I would ship the logistic regression. It has the highest cross-validated AUC (0.878), and its train accuracy (0.902) is close to its cross-validated accuracy, so it is not overfitting. I rejected `dt_entropy` because its train accuracy is 1.000 while its cross-validated AUC is only 0.671, a clear sign of memorising the training rows, and `rf_100` because it also fits the training rows perfectly (1.000) yet its cross-validated AUC (0.851) is still below the logistic regression's two-standard-deviation range. `gb_lr0.1` (AUC 0.870) is the closest rival and its range overlaps the logistic regression's, so it cannot be called worse. The cost of my pick is that a linear model cannot capture interactions between features, so it may miss patterns that boosting finds; in return it is fast, easy to explain through its coefficients, and has the lowest overfitting risk.

### D-3. Handling imbalance

I would ship `class_weight="balanced"`. It raises recall from 0.348 to 0.758 and F1 from 0.455 to 0.500, so far more of the real churners land on the call list, and it needs no synthetic rows. SMOTE gives almost the same result (recall 0.742, F1 0.498) with extra machinery. The cost is accuracy, which drops from 0.885 to 0.791, and precision, which drops from 0.657 to 0.373, so many more subscribers are contacted who would have stayed, and each wasted contact costs INR 500.

### D-4. Threshold by money

The net-value threshold is 0.30 with a net value of about INR 27,160 on the 478 test subscribers. The F1-optimal threshold is 0.25 and nets about INR 26,700, so choosing by F1 loses about INR 460. If the contact cost doubled to INR 1,000, the net value of each row falls by INR 500 per contact, and the best threshold moves up to the top of the grid, 0.70, with about INR 8,880. The best threshold is therefore at or beyond the edge of what we tested, and the grid would need to be extended above 0.70 to find the true optimum.

### D-5. Reading the coefficients

First, `usage_change_pct` has the largest negative coefficient (−0.94), so falling usage signals churn: flag subscribers whose usage dropped and contact them before they leave. Second, `contract_one-year` (−0.43) and `contract_two-year` (−0.56) are negative, so offer month-to-month subscribers a discount to move to a longer contract. The coefficients do not prove causation: they describe associations in past data, so a subscriber on a two-year contract may be loyal for other reasons, and pushing someone onto a longer contract is not guaranteed to reduce their churn.