# Experiment B · prospective designs

These are hypotheses for a separate study. The completed 2026 comparison is closed. No scores or weights in Experiment A change. The functions in proposals.py support isolated examples. They have no file access and no link to the serving models.

## Can richer relations improve a one-week prediction?

An inspection of all 28,254 eligible catalog metadata records, including products with no matched prices, found **28,254 numbers and rarity labels but no artist, Pokédex ID or generation fields** in extendedData. Repeat the inventory with catalog_check.py. The present graph's name heuristic cannot validate a species. Catalog expansion and rarity are usable immediately as candidate layers once the observation time is checked.

- Link a permitted, versioned [TCGdex card record](https://tcgdex.dev/reference/card) by normalized expansion, language, collector number and product name. Its illustrator and dexId fields are optional. Keep all listed species for multi-character cards. Record matched, ambiguous, missing and rejected outcomes. Manually double-check a stratified sample by era, language and promo status. Never infer species from price.
- Define generation as the first game generation of each species, recorded with a dated species mapping and provenance. Keep expansion era separate. Unresolved entities contribute no edges for that layer. Use separate relation matrices for species, expansion, artist, rarity and generation. Set edge strength to overlap divided by union for multi-valued tags. Exclude every finish of the focal product, remove inactive peers, normalize each nonempty row to one and include missing-neighbor flags.
- For the sixth relation, estimate correlations of trailing market-adjusted returns using the preceding 180 calendar days ending at t−1. Require 90 paired returns and positive variance, shrink by n/(n+60), keep the 10 strongest positive correlations and row-normalize. Record zero rows. Compute in chunks on a fixed schedule, with stable product ordering for ties. Compare to degree-matched shuffles and a no-correlation ablation. Dense rarity links require a scale check.
- First use one- and seven-day neighbor means with a shared learner. Test each relation's omission and a pooled version. Treat [relational graph convolution](https://arxiv.org/abs/1703.06103) as motivation for retaining relation-specific transforms. Its original tasks do not establish collectible forecasting performance.

## Can a learner correct a quantitative forecast?

Train the quantitative anchor q on past outcomes only, initially the existing constrained reversion rule. Generate rolling out-of-fold residuals e(t,h) = ln(P(t+h)/P(t)) − q(t,h). The second learner trains only on those residuals with t+h strictly before its fit date. Candidate forecast = q + λ f(financial, peers, events, attention). Fit a ridge correction first, then an absolute-loss tree correction. Choose λ from 0, 0.25, 0.5, 1 in development. Include the uncorrected anchor and a direct learner with identical inputs and training budget. Never fit the correction to in-sample residuals. Recalibrate the combined predictor separately.

## What counts as evidence of demand?

[GDELT](https://www.gdeltproject.org/data.html) measures news. The current collector kept two distinct matches on the first day. A URL or a positive headline is weak evidence of collector opinion. Future classification should require an exact set and number or an unambiguous product alias. Keep species and set mentions at their own level. Preserve a source-specific count, deduplicated share, disagreement, classifier confidence and unavailable flag. Score only after publication, collection and processing have completed. Do not try to reconstruct discarded titles.

[Wikimedia page views](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html) could give species-level attention for a stable article mapping. They cannot identify a particular finish or sentiment. An opt-in card watchlist or short survey with clear consent and withdrawal would give a more direct signal. Keep counts separate from sentiment. Require documented access, purpose, retention and training permissions before any collection. The app keeps holdings and alerts on-device and does not silently donate user activity.

Proposed measures are log(1 + unique mentions), an anomaly relative to the prior 28 complete days, and mean human-validated sentiment per card. Keep missing tone null. Audit entity matches, relevance, precision, recall, inter-rater agreement and probability calibration on a blinded, time-separated labeled set. Report coverage and selection effects. Use an identical missingness mask in the comparisons with and without sentiment. Do not scrape restricted feeds.

## Delayed, typed event propagation

For announcement, release, reprint and rule-change classes k, retain source, event time, first availability, impacted editions, sign if independently coded and reliability. Represent lead-up and occurrence separately. Start impulses after the latest of availability and the time relevant to the feature. Deduplicate repeated coverage.

For class k use state z(k,t) = u(k,t) + ρₖ [(1−aₖ) I + aₖ Σᵣ πₖᵣ Wᵣ(t−1)] z(k,t−1). The vector u contains newly available direct exposures. Use 0 ≤ ρ < 1, 0 ≤ a ≤ 1 and nonnegative relation weights summing to one. Nonnegative row-substochastic layers bound propagation in the maximum norm. Start with seven-day decay and equal weights. Select alternatives in development only. Compare to direct-only, no-event, shuffled-time and unrelated-set placebo controls. Keep same-day edges unavailable and account for overlapping events. A forecasting gain alone cannot establish causality.

## Separation and decision rule

1. Start a new data directory after the prior study. Save receipts for quotes, graph membership and news availability. Establish the first day D after December 17, 2026 with complete approved inputs and prospective timestamped predictions. Record gaps and never move D based on performance.
2. Proposed schedule relative to D uses days 0–179 for feature history, 180–359 for training, 360–449 for model selection, 450–539 for interval calibration and 540–719 for a single future test. For every block require targets inside the block. Purge at least the forecast horizon at each boundary. Extend collection before locking if power or coverage is inadequate, documenting the rule before any test.
3. Compare against persistence, financial XGBoost and the historical recipe refit on identical prospective cases. Set the primary contrast to seven-day date-weighted log MAE of residual learning versus direct learning with the same inputs. Predeclare secondary layer, sentiment and propagation contrasts, Holm correction, block sensitivity and minimum sample by event type. Include USD error, median and tail interval widths, coverage by volatility and cost scenarios. Keep raw scores even when poor.
4. Freeze code, study manifest, dates, input vintages and estimators before scoring the new test. An immutable prediction ledger needs a generated time strictly before the target, a data cutoff, feature version and eligibility flag. Unavailable scores remain missing. No prospective test has run.
