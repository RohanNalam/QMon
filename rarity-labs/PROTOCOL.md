# QMon research protocol

The original pilot, baseline outputs and study database are unchanged. The July 1 through December 16, 2026 window is reserved for exactly one retrospective evaluation. The second experiment starts with live collection on December 17 and cannot retroactively change Experiment A.

## Run order

Use Python 3.11 from the project virtual environment, the project working directory and requirements-research.txt. Keep files in data and cache private. See README.md for the original audit and baseline preparation.

| Stage | Script or record | Meaning |
|---|---|---|
| Source integrity | data/history.audit.json | All archive dates, receipts, original pilot preservation, cohort and SQL checks |
| Study boundary | study_lock.py and study.lock.json | Verify catalog, cohort, file identity and baseline hashes. Only the development array ends on June 30 |
| Financial inputs | financial.py | Build daily, paired-market indices and card features |
| Leakage checks | check_design.py | Reconcile exact cases, thresholds and observed endpoints with the previous forecasts |
| Network | network.py and events.json | Construct time-dependent neighbors and historical event features |
| Development | run_research.py | Store every matched validation forecast, the fit windows, parameters and versions |
| Validation | compare.py and economics.py | Score stored outcomes, ablations, calibration and simulated execution |
| Final lock | confirmatory.lock.json | Bind the actual configuration, code, event list, weights and evaluation rules |
| Final evaluation | confirmatory.py | Each horizon is written once. Intermediate files are private. An existing completed receipt prevents repetition |
| Independent reconciliation | verify_final.py | Recompute daily losses and compare sampled prices against SQLite |

The lock is an application-level integrity check, not encryption. Retain the hashes and archived scripts externally for stronger independent reproducibility. The local project has no Git commit history. A later model change requires a new future evaluation window. Do not use the completed window for another model selection cycle.

### Numerical conventions

Price is USD per printing. h is one of 1, 3, 7, 14 and 30 calendar days. Target = log(P[t+h]/P[t]). All models share a 31-price consecutive input requirement. Nonpositive or absent endpoints stay unscored. A model at cutoff c can fit a row only if t+h < c. Refit monthly with an expanding window, including already-matured outcomes from prior months. Features update daily. Slopes, normalization and trees use the training sample only. There is no random time split.

The financial tensor contains log price, lagged log returns, 90-day availability, daily return volatility, moving-average deviations, RSI, drawdown, unchanged streak, change count, past market exposure and jump flags. An unavailable 90-day return has a zero sentinel and a separate availability flag. The market input averages other products' paired log returns, excluding every printing of the focal ID. Both broad indices rebalance every day among printings with adjacent positive prices. The geometric series compounds the mean log return. The price-weighted series compounds the ratio of sums. Neither is an executable portfolio.

The graph has one node per product and printing. Name keys are heuristic, not verified species assignments. They can group trainers, repeated product names and non-Pokémon cards. A row of each adjacency operator averages active printing neighbors with a shared normalized name or expansion. Every alternate finish of the same product is excluded. Empty neighborhoods contribute zero. The shuffled comparison permutes product labels within the first active finish's price band and rarity each day, with seed 97421. One path of permutations is a diagnostic, not an exhaustive randomization study.

Historical events are a selective, retrospective register of first-party notices. Each record stores the canonical URL, dated notice, scheduled release, named entities and collection date. Some entries represent release-day notices only. Neither contemporaneous collection nor complete news coverage is claimed. No market reaction was used to choose dates. Starting the calendar day after notice or launch, a pulse halves every seven days and stops after 28 days. Name matches receive announcement exposure. Set members and named entities receive release exposure. The combined signal diffuses for one and two steps using the equal-weighted average of the two neighborhood operators. This models exposure, not causal transmission.

### Forecast specifications

- The past-price benchmarks are persistence, a seven-day simple average, 30-day log drift and market adjustment. See data/analysis/report.md.
- Linear and ridge fit direct horizon log returns. AR is a pooled direct regression on yesterday's return. Kalman applies a fixed-gain local level filter to 31 log prices. Graph is a ridge regression using graph features alone. Standardized ridge has penalty 0.01 times the number of training rows.
- GBM uses the plug-in expected price implied by the 30-day mean and variance of log returns. OU uses a horizon-specific fitted reversion fraction toward the trailing mean log price constrained to [0,1]. Jump separates returns exceeding both 8 log percentage points and three trailing standard deviations. It combines mean jump contribution with a driftless diffusion correction. These are reduced-form benchmarks, not fitted continuous-time likelihoods.
- Trees fit at most 120 uniformly sampled eligible printings each day before target availability filtering, seed 20261217. Every eligible validation and test case is predicted. XGBoost uses absolute loss, 40 rounds, depth 4 and learning rate 0.10. LightGBM uses Huber loss, 40 rounds, depth 4 and learning rate 0.07. Price features include market data except XGB_local.
- XGB_name and XGB_shuffled add one seven-day peer return. XGB_graph adds four graph features. XGB_events adds two direct pulses. XGB_direct_graph has both. XGB_full additionally includes the two propagation features.
- RHM minimizes date-weighted absolute error with a 0.0001 squared penalty toward uniform weights. Its nonnegative simplex mixes persistence, ridge, OU, LightGBM and XGB_full. Weights use only targets observed by September 30, 2025 from forecasts starting June 1. An October 1 refit supplies calibration pairs through December 31. The 80% half-width in log units uses the finite-sample 80th percentile of absolute errors divided by max(0.01, daily volatility times square root of h), rescaled at each origin.
- Ablations substitute retrained trees with specific inputs removed while holding mixture weights fixed. RHM_no_graph removes the relationship features and propagation but retains direct events. RHM_no_events keeps the graph and omits all event features. RHM_no_spread keeps both direct signals and price relationships. RHM_price removes both extensions. Sentiment tests are unavailable until real prospective observations mature.

### Inference and simulation

For every origin average absolute log errors across the same scorable printings. Then average across dates. The 12 paired seven-day contrasts use 5,000 moving-block resamples with 14- and 28-day lengths. Sign tests flip nonoverlapping 14-day sums, including the last shorter block. The Holm correction covers the family of 12 contrasts. The sign tests require approximately independent, symmetric block differences. Intervals are unadjusted percentile intervals. All inference is approximate given dependence, limited blocks and evolving market conditions.

The simulation starts with USD 1,000, selects up to ten distinct products and buys at most one copy per product. The next-day quote plus a one-way spread must fit a limit of the smaller of USD 100 and one tenth of cash. Restrict origin prices to USD 1 through 95. Exit after seven days plus the scenario delay, subtracting spread, fee and shipping. Missing entries are skipped. Missing exits receive zero recovery. Exposure does not overlap between cycles. Immediate and buy-and-hold controls buy the same seeded initial basket. Immediate sells after one day plus delay. Buy-and-hold uses the final observed day. The net policy requires positive forecast gains after modeled costs.

| Scenario | Fee | Each spread | Shipping | Delay | Minimum changes in prior 30 days |
|---|---:|---:|---:|---:|---:|
| Low | 5% | 1% | USD 1 | 0 | 1 |
| Central | 10% | 2% | USD 1.50 | 3 | 4 |
| Stress | 15% | 5% | USD 3 | 7 | 8 |

These assumptions are research scenarios. The seven-day signal is evaluated under a longer execution period when delay is positive. Quote changes are an activity proxy. No actual bids, sales, fees, inventory or fills are observed.

## Prospective information

Run collect_tone.py once daily at 19:15 New York time. On this device the scheduled automation is named Rarity Labs daily news tone. Cache setup uses headline_model.py. The code reads twelve public English GKG batches per UTC date at two-hour intervals. Only the first 15-minute batch in each interval is sampled. URL paths must contain Pokémon plus a card-related token and exclude Pocket. Canonical document hashes are deduplicated within each UTC date. Discard document text after inference. Counts scanned are summed across batches and can include repeats. Zero hits means a missing tone, never zero sentiment.

The original document-level tone is distinct from the local neural title score. The latter is twice the positive class probability minus one. SST-2 uses movie reviews, so its output is an uncalibrated proxy in this domain. Confirm relevance and label quality with human review before making a research claim. These are news features, not measurements of social-media users or collector opinions. No restricted social feed has been collected. An aggregate becomes eligible only after its recorded availability time. All 12 batches must be present. Model downloads are pinned and verified locally.

- [GDELT data and access](https://www.gdeltproject.org/data.html) and [GKG field definitions](https://data.gdeltproject.org/documentation/GDELT-Global_Knowledge_Graph_Codebook-V2.1.pdf)
- [DistilBERT sentiment model](https://huggingface.co/distilbert/distilbert-base-uncased-finetuned-sst-2-english) and [ONNX conversion](https://huggingface.co/Xenova/distilbert-base-uncased-finetuned-sst-2-english)
- [TCGCSV documentation](https://tcgcsv.com/docs) and [archive FAQ](https://tcgcsv.com/faq)

Data collection, local storage, redistribution and commercial service are separate questions. Public access to source files is not a redistribution license. Do not expose the price history, raw user data or model weights publicly without rights review.
