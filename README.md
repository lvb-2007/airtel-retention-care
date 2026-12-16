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

# 4. Parts B to E: add each command here, in order, as you build them
```

The API token is read from the `CARE_API_TOKEN` environment variable and falls back to the public `demo-key`. No real key or `.env` file is committed.

## Repository layout

| Path | Contents |
|---|---|
| `generate_data.py`, `mock_llm.py`, `mock_api.py`, `run_queries.py` | Provided files, committed verbatim |
| `part_a_ingest.py` | Paginated ticket fetch with retry, backoff and dedupe |
| `schema_check.py` | Schema validation, no normalisation |
| `part_a_clean.py` | Audit, validation report, cleaning, imputation experiment |
| `data/clean/` | Cleaned subscribers, tickets and monthly usage |
| `outputs/` | Audit, validation, ingest, clean-log and experiment reports |

## Part A: Ingest, Validate and Clean

### A-1. Which audit findings would distort a churn model most?

The three most damaging findings are duplicates, missing or invalid tenure, and fragmented contract labels. The 30 exact duplicates and 20 key duplicates (`exact_duplicate_rows`, `key_duplicate_rows_after_exact`) would count some subscribers twice and could put copies of the same person in both the train and test sets, inflating accuracy. Tenure is one of the strongest churn predictors, and `missing_tenure_months` is 90 with another 6 values out of range (`tenure_out_of_range`), so leaving these unfixed would bias the model. `contract_distinct_raw` is 13 although only 3 contract types exist, so one real group would be split across many categories and its churn signal diluted.

### A-2. Imputation trade-off

I imputed `monthly_charges_inr` with the median within `plan_id`. On 200 hidden charges the mean absolute errors were 50.25 for `plan_median`, 194.38 for `global_mean` and 187.15 for `global_median`. Choosing a global statistic instead would have cost about 137 to 144 rupees per imputed subscriber, because charges depend strongly on the plan. The global median would be the better choice if `plan_id` were unreliable or if some plans had too few rows for a stable median, since a plan-level median from a handful of rows is noisy.

## Part B

_To be added._

## Part C

_To be added._

## Part D

_To be added._

## Part E

_To be added. Send me the Part E task text and I'll fill this in._
