# What moves Ontario grocery prices?

CMPT 353 project. **To what extent do fuel prices, the exchange rate,
inflation, Toronto weather, global climate patterns and geopolitical
uncertainty affect monthly Ontario grocery prices?**

Two Statistics Canada retail-price tables are reconciled into a single 31-year
Ontario price series, split into five product categories, and then predicted
six months ahead from fifteen economic, climate and geopolitical variables
(fourteen for the overall basket and seafood, which have no regional drought
composite).

## Requirements

```
pip install pandas numpy scipy scikit-learn statsmodels matplotlib requests openpyxl
```

Python 3.11. `openpyxl` is needed only for the policy-uncertainty workbook.

## How to run

Run in this order. Each step writes to its own `outputs_*` folder, and every
later step reads what the earlier ones produced.

| # | file | what it does | network |
|---|---|---|---|
| 1 | `01_grocery_product_overlap_validation.ipynb` | Decides **which** products can be compared across the two StatCan tables. Tests 38 candidate matches over the 2017–2022 overlap and marks each Merge / Do not merge. | no |
| 2 | `02_grocery_price_merge.ipynb` | Actually combines them. Growth-splices 25 products back to 1995 and builds the overall basket index plus five category indices. | optional* |
| 3 | `03_download_predictors.py` | Downloads the eight predictor sources into `data_raw/`. | **yes** |
| 4 | `04_predictor_cleaning_and_merge.ipynb` | Cleans every predictor to monthly, applies the transformations, joins everything into `final_table_for_modeling.csv`. | no |
| 5 | `05_statistical_analysis.ipynb` | Inference: which relationships are real. Regression, ANOVA, Bonferroni, robustness checks. | no |
| 6 | `06_prediction_models.ipynb` | Prediction: 18 model configurations per category, validated and tested. | no |

\* step 2's final section fetches official CPI to cross-check the basket; it is
wrapped in a try/except and skipping it changes nothing else.

```bash
python 03_download_predictors.py
```

The download script takes source names to fetch only some (`python
03_download_predictors.py fuel mei`) and `--force` to re-fetch. It retries on
network errors, which is necessary — several of these servers time out
intermittently.

The two StatCan price tables are **committed to the repository** (`18100002-eng (1)/`
and `18100245-eng/`), so steps 1 and 2 need no download.

## Data sources

| theme | variable | source |
|---|---|---|
| target | retail food prices, Canada 1995–2022 | StatCan 18-10-0002 (discontinued Feb 2022) |
| target | retail food prices, Canada + Ontario 2017– | StatCan 18-10-0245 |
| economic | diesel and regular gasoline, weekly | Ontario fuel price survey, data.ontario.ca |
| economic | CAD/USD, monthly | StatCan 10-10-0009 + 33-10-0163 (Bank of Canada) |
| economic | Ontario energy CPI, core CPI | StatCan 18-10-0004 via Web Data Service API |
| climate | Toronto daily weather | NASA POWER (43.6532 N, −79.3832 W) |
| climate | statewide drought (PDSI) | NOAA climdiv |
| climate | ENSO (MEI v2) | NOAA PSL |
| geopolitical | geopolitical risk (global + Canada) | matteoiacoviello.com |
| geopolitical | economic policy uncertainty | policyuncertainty.com |

## Key decisions

**The two price tables cannot be joined.** 18-10-0002 is Canada-only and ends
in Feb 2022; 18-10-0245 has Ontario detail but starts in 2017. They were
collected differently (in-store survey vs retailer scanner data), so stacking
them creates a false jump at the seam. Instead each product is **growth
spliced**: real Ontario data from 2017 on, and before that the Canada series
rescaled by one constant so the two line up. Multiplying by a constant leaves
every percent change untouched, so the estimated years carry Ontario's price
level and Canada's growth.

**Acceptance gates were fixed before any statistic was computed** — a matched
product enters the basket only if the two tables' changes correlate and their
price ratio is stable over the overlap. 25 of 38 candidates passed.

**The splice anchor is a median, not a mean.** The new table's first months
contain implausible readings (Ontario 1 L milk reads 2.13 in January 2017 and
2.33 in March, against ~2.85 for every month after). A mean anchor would have
biased 22 years of estimated milk prices by −3.4%.

**Everything trending becomes a year-over-year percent change.** On raw levels
the grocery basket correlates with core CPI at 0.988 — but that is just two
series rising together over 30 years. On year-over-year changes it is 0.346.
The same comparison for gasoline goes from 0.864 to −0.195.

**Drought is matched to each category's supply region**, decided in advance:
California/Washington/Florida for fruit and vegetables; Kansas/Nebraska/Texas/
Iowa for meat; Iowa/Illinois/Kansas for grains and pantry;
California/Wisconsin/Iowa for dairy. Seafood gets none — canned salmon has no
crop supply chain.

**Two feature sets are run and compared.** *External only* gives the models
the economic, climate and geopolitical variables and nothing else.
*External + own history* adds the category's own inflation from 6, 9 and 12
months earlier — what a realistic forecaster would actually have. The
external-only score measures what outside conditions explain on their own; the
gap between the two measures the extra predictive information carried by the
category's own past inflation. Neither number means much without the other.

**Splits respect time order and are never shuffled**: train 1997–2015,
validation 2016–2022, test 2023–2026. Three splits rather than two, because
validation scores stop being honest once they are used to choose a model.

**Chosen models are refitted on training + validation (1997–2022) before the
final test.** Selection is finished at that point, so withholding the
validation years would only handicap the final fit — and here it would do real
damage, since grocery inflation never exceeded ~7% before 2016 while the test
period is the tail of an 11% spike. Without the refit, every model would be
tested on a regime it had never observed. This is also `GridSearchCV`'s default
behaviour. The test set is still never used for fitting or selection.

**Configurations where no candidate beat a constant prediction on validation
are flagged.** Reporting a test score for the "best" of a set of models that
all failed would describe the least-bad failure, not a forecast. The flag is
decided on validation, before the test set is touched.

## Findings

**Inference** (`outputs_for_05_statistical_analysis/`): 32 of 88 pairwise tests
survive a Bonferroni correction, against 4.4 expected by chance. Diesel prices
and ENSO are the most consistent signals, significant for five and four of six
categories. Toronto's own weather is significant nowhere — grocery prices in
Ontario are set by continental supply conditions, not local weather.

**The regressions use Newey–West (HAC) standard errors.** A year-over-year
change is the sum of twelve consecutive monthly changes, so neighbouring
observations are built from windows overlapping in eleven of their twelve
increments. Durbin–Watson statistics of 0.45–0.67 confirm the resulting
autocorrelation, which makes ordinary standard errors far too small. Correcting
them roughly **halves** the number of significant coefficients, from 38 to 19
(8 under Bonferroni) — the honest count. The pairwise `linregress` screening in
section 1 has no equivalent correction available and carries the same optimism
uncorrected.

The ENSO ANOVA rejects equal means for all six categories on the full data, but
**does not survive** the robustness check on annually spaced observations (0–1
of 11 samples significant). Levene's test also rejects equal variance for every
category, so that ANOVA assumption is genuinely violated rather than borderline.
The ENSO result should be read as suggestive, not established.

**Prediction** (`outputs_for_06_prediction_models/`), test R² on the untouched 2023–2026 period.
A positive R² means the model performs better than a constant prediction equal
to the test-set mean.

| category | external only | + own history | gain |
|---|---|---|---|
| Grains and pantry | **0.63** | 0.59 | −0.03 |
| Overall basket | **0.49** | 0.43 | −0.06 |
| Fruit and vegetables | **0.37** | 0.41 | +0.04 |
| Meat and poultry | −0.36 | **0.16** | +0.52 |
| Seafood | −0.50 | 0.04 | +0.54 |
| Dairy and eggs | −1.04 † | **0.21** | +1.25 |

† no candidate model beat a constant prediction on validation, so this
configuration has no validated predictive signal and its test score describes
the least-bad of a set of failed models.

**The categories split cleanly into two groups.**

For **grains and pantry, the overall basket, and fruit and vegetables**, external
conditions alone predict inflation six months ahead — and adding the category's
own price history changes almost nothing (−0.03, −0.06, +0.04). These are the
commodity-linked categories: wheat, corn, sugar and cooking oil are globally
traded, and produce responds to growing conditions.

For **meat, seafood and dairy**, external conditions carry no usable signal at
all, and essentially all predictive information comes from the category's own
past values (+0.52, +0.54, +1.25). These are the domestically produced or
supply-managed categories, where prices are set by regulated formulas or move
with a slow, sticky pass-through the external variables do not capture.

**An unusually clean demonstration of the overfitting diagnostic.** The lecture
teaches comparing training against validation scores. Here that comparison
predicts test performance almost perfectly:

| category | best model | train R² | valid R² | gap | test R² |
|---|---|---|---|---|---|
| Fruit and vegetables | PCA(10) + Linear | 0.26 | 0.36 | **−0.10** | 0.37 |
| Overall basket | PCA(5) + Linear | 0.28 | 0.33 | **−0.05** | 0.49 |
| Grains and pantry | PCA(5) + Linear | 0.24 | 0.12 | **0.12** | 0.63 |
| Meat and poultry | Random forest | 0.90 | 0.13 | **0.76** | −0.36 |
| Seafood | Gradient boosting | 0.94 | 0.04 | **0.91** | −0.50 |
| Dairy and eggs | Neural net | 1.00 | −0.01 | **1.00** | −1.04 |

Every model with a small gap generalised; every model with a large gap failed.
The three that worked are all PCA-plus-linear pipelines, where dimension
reduction limits how much the model can memorise; the three that failed are the
high-capacity models, which fit the training years almost perfectly and learned
nothing transferable.

**Diesel is the strongest external predictor overall**, ahead of regular
gasoline — consistent with freight costs reaching shelves, since trucks run on
diesel.

**The pre-registered drought hypothesis held for exactly one category.** For
fruit and vegetables, its own California/Washington/Florida composite is the
most important variable in the model, beating both the US average and every
other region. For meat, grains and dairy the predicted region ranked third or
worse — and for grains it had the wrong sign. Reported as it came out.

## Outputs

- `outputs_for_01_grocery_product_overlap_validation/` — cross-table validation results and per-product figures
- `outputs_for_02_grocery_price_merge/` — merged prices (long and wide), basket and category indices, scale factors, seam checks, flagged readings
- `outputs_for_04_predictor_cleaning_and_merge/` — `final_table_for_modeling.csv` (366 months × 24 columns) and predictor levels
- `outputs_for_05_statistical_analysis/` — pairwise tests, OLS summaries and coefficients, ANOVA, Tukey, robustness, regional drought
- `outputs_for_06_prediction_models/` — validation scores for all 18 configurations, test results, permutation importances

## Limitations

- Everything before 2017 is an **estimate** of Ontario prices built from Canada
  growth rates, labelled as such in the `source` column of the merged data.
- The basket is **equal-weighted**, not expenditure-weighted: a can of soup
  counts as much as a kilogram of beef.
- **Seafood is one product** and dairy rests on three, so those two category
  indices are far noisier than the other three.
- Drought data is **US only**. There is no Canadian growing-condition data
  here, which matters for domestically produced food.
- Because targets are year-over-year changes, neighbouring months share eleven
  of twelve months. Observations are far from independent, so p-values are
  optimistic; the robustness check quantifies how much.
- The test period covers the decline from the worst food inflation in forty
  years. Models trained on 1997–2015 never saw anything like it, and no
  time-ordered split can avoid putting the unusual years last.
- All relationships are **correlational**. Diesel predicting grocery inflation
  is consistent with freight pass-through, but also with both responding to
  global energy demand.
