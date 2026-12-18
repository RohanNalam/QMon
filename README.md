# QMon · Rarity Labs

QMon asks whether past prices, related cards and public expansion announcements help forecast the future market price of an English Pokémon card. It studies **market reference quotes in USD**. The archive does not identify actual sales, card condition, grading, available inventory or the price a collector could obtain.

## Start here

Read the **research status report**, `rarity-labs/output/research-status.html`, or its Markdown version in the same folder. It documents every forecasting equation, training window, observed sample count, learned weight, validation score, held-out result, ablation, statistical test and economic scenario. The research manuscript gives the main findings in ten pages, and figures in `rarity-labs/output/figures/` accompany the report.

> **Not in this repository.** Everything under `rarity-labs/data/` and `rarity-labs/output/` is created when the study runs on your own computer. Those files are built from TCGplayer prices, which this project has no right to redistribute, so the paths in this README show where they appear after a run. The manuscript is shared by email on request.

**Experiment A is complete.** Its evaluation was released once. Use the saved files to review it. Keep the original code, locks, archive, databases, receipts, forecasts and scores in place.

| Seven-day held-out result | Log MAE | USD MAE | Reduction in log error |
|---|---:|---:|---:|
| Unchanged price | 0.04018437 | $1.46696 | 0.00% |
| XGBoost with financial inputs | 0.03938013 | $1.46605 | 2.00% |
| Rarity Hybrid Model with historical inputs | 0.03937964 | $1.46681 | 2.00% |

The seven-day test covers 2,262,323 observed outcomes on 162 dates across 12,490 products and 14,391 printings. The July fit used 96,732 training cases. The December fit used 115,073. Earlier training examples appear in multiple monthly fits. The forecast target is a future reference quote.

The graph comparison gave a difference of −0.00000049 in log MAE with a 95% interval from −0.00006918 to 0.00004414 and Holm-adjusted p = 1.00. The fitted seven-day mixture put essentially all weight on XGB_full. **There is no demonstrated advantage from adding the graph, propagation or blending.** Seven-day RHM intervals covered 80.00% of cases by date, but 310 individual intervals exceeded $10,000 in width. Simulated ranked purchases left $769.39 of $1,000 under central costs. The cost-aware rule bought nothing.

## Explore the application

Open the [local explorer](http://127.0.0.1:8765/) while the preview server is running. It reads the historical database in read-only mode. To start it from QMon after a restart, use the commands below. A fresh checkout needs the private research files and Python environment described under Setup. Run the npm command only on initial installation or when restoring web dependencies.

~~~powershell
Set-Location .\rarity-labs
npm.cmd ci --prefix web --ignore-scripts --no-audit --no-fund
.\.venv\Scripts\python.exe server.py
~~~

- **Explorer** searches by card, collector number, printing, expansion or product ID. Try SWSH261. Compare two of the 26 stored methods at 1, 3, 7, 14 and 30 days. Drag or zoom, change the history length and enable indicators. The dots are stored estimates. Connecting lines guide the eye. Missing observations remain gaps. Only RHM has an estimated 80% range. The shaded range can be exceptionally wide.
- **Card pictures** load straight from TCGplayer’s image server; nothing is copied. `card_images.py` records which cards have one in `data/card_images.json`. Run it again after a newer product catalog is saved under `cache/catalog/`.
- **Export** provides a high-resolution PNG, SVG, a quote and projection CSV, or the browser print dialog for PDF. The CSV contains available historical observations for the selected printing and displayed forecasts through the selected horizon. Keep exports private.
- **Collection** saves one total quantity and average unit cost per printing in the current browser. The quoted value, matched cost, change on paired seven-day prices, expansion weights and covered RHM projection exclude unavailable prices. These are snapshot estimates. Clearing site storage removes local holdings and alert rules. Export holdings first.
- **Alerts** checks projected prices or percentage moves on page load and after edits. A match is a local indication. No service sends notifications or executes transactions. The current estimates use December 16, 2026 as their origin. They were generated December 18 UTC. The one-day target had already passed. These are archived estimates and cannot count as prospective validation.
- **[Research](http://127.0.0.1:8765/#research)** switches between validation and test scores, with seven-day significance and cost results. The [local API guide](rarity-labs/web/README.md) documents the data behind each view.

On this computer the site listens on this device only. [deploy/README.md](rarity-labs/deploy/README.md) covers running it on a public server with a domain and HTTPS. TCGplayer's written permission is needed before it is opened to other people. There are no user accounts. There are no fabricated volume, condition, grade, OHLC, probability or 90-day outputs.

## Research files

| What you want to know | Where to look |
|---|---|
| Which observations passed the data checks? | Quality report (`rarity-labs/data/history.quality.md`) and full audit (`rarity-labs/data/history.audit.json`) |
| What happens if tomorrow’s forecast is simply today’s price? | Baseline analysis (`rarity-labs/data/analysis/report.md`) |
| How much can a single card change the results? | Influence check (`rarity-labs/data/diagnostics/influence_7d.md`) |
| How do the models and simulations work? | [Methods, equations and assumptions](rarity-labs/PROTOCOL.md) |
| Which data, settings and dates were locked? | [Study design](rarity-labs/study.lock.json) and [final protocol](rarity-labs/confirmatory.lock.json) |
| How do I recover the archive after an interruption? | [Ingestion guide and original pilot notes](rarity-labs/README.md) |
| Which feature sources can be used for each experiment? | [Historical event register](rarity-labs/events.json), [later notices](rarity-labs/events_final.json) and live data folder (`rarity-labs/data/alternative/`) |
| Where are the saved forecasts and metrics? | Validation (`rarity-labs/data/research/experiments/validation.csv`), test (`rarity-labs/data/final/results.csv`), ranges (`rarity-labs/data/final/calibration.csv`), paired tests (`rarity-labs/data/final/paired_7d.csv`) and economic scenarios (`rarity-labs/data/final/simulation.csv`) |
| Did the archived checks pass? | Verification receipt (`rarity-labs/data/final/verification.json`) and release receipt (`rarity-labs/data/final/completed.json`) |
| How should new ideas be evaluated? | [Experiment B design and sources](rarity-labs/extensions/README.md) and [isolated research prototypes](rarity-labs/extensions/proposals.py) |

The original study proposal, `QMon-study.md`, is kept off GitHub. It records the early research question and unverified pilot claims, so use the audit and completed runs for current numbers. The original pilot files are kept unchanged outside this repository. All work takes place inside this project.

## How to read the study

The importer checked all 1,043 available calendar dates between February 8, 2024 and December 16, 2026. This falls short of a full three years. Of 43,534,504 source rows it linked 39,930,654 to 28,165 products and 42,560 printings. The research screen retained 13,720,384 observations before checking whether each price was usable. Of those, 13,591,203 had positive prices. A card with several finishes can have several quotes on one date.

A **printing** is a product ID plus a finish such as Holofoil. A **forecast origin** is the day on which the model makes its estimate. The **horizon** is the calendar gap until the target date. A seven-day forecast made on June 1 is scored against June 8, even if another date has a nearer available price. Missing targets remain unscored.

**Persistence** predicts no price change. **RHM**, the Rarity Hybrid Model, learns how much weight to give five forecasts. A **graph** links observed printings that share a normalized name or set. An **ablation** drops one input family and repeats the comparison. An improvement over persistence does not by itself prove the graph helped. For that question compare RHM with RHM_no_graph.

**Log MAE** is average absolute error in the predicted log price change. Lower values are better. Give each forecast date equal weight. **Skill** measures the fractional reduction in that error relative to persistence. A 2% skill score means 2% less error, not a 2% investment return. A nominal 80% interval aims to contain four out of five outcomes across a sample. It makes no guarantee for an individual card.

## Setup on Windows

Use Python 3.11 and PowerShell. Start in QMon. If this machine already has the project environment, skip installation.

~~~powershell
Set-Location .\rarity-labs
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-research.txt
~~~

If you already have the environment, change into rarity-labs once and run these checks. They do not fetch data or fit new models.

~~~powershell
.\.venv\Scripts\python.exe -m unittest -q
.\.venv\Scripts\python.exe verify_pilot.py
.\.venv\Scripts\python.exe verify_analysis.py
~~~

The existing project contains the database and archived files. A code-only copy does not include those private files. Preserve the working environment, data and cache. Reuse existing archives according to the [provider guidelines](https://tcgcsv.com/docs). Keep sufficient free disk space for the database, archive cache, model arrays and Parquet files. The ingestion scripts use Windows file locks.

## Data boundaries

| Period | Role |
|---|---|
| February 8, 2024 to May 31, 2025 | Initial fit and price-history features |
| June through September 2025 | Ensemble weights, restricted to outcomes known by September 30 |
| October through December 2025 | Prediction interval calibration |
| January through June 2026 | Development validation and ablations |
| July 1 through December 16, 2026 | One final retrospective evaluation under fixed rules |
| December 17, 2026 onward | Separate prospective news collection |

A monthly refit can use outcomes from previous months only once they are observed. All models face the same eligible cases for a given date and horizon. Seven days is primary. One, three, fourteen and thirty days are secondary.

**Do not delete the locks or repeat the final evaluation to choose a better model.** Final results can be verified from disk. A new model needs a fresh evaluation period. The locks detect changes in this workflow and do not restrict direct file access.

## Files and reproduction

All paths below start in rarity-labs.

- data/history.sqlite contains the archived quotes. Use study_prices for the screened historical panel. prices also contains a separate 455-row pilot daily snapshot.
- data/analysis contains four original benchmarks and training-only exploration. data/research contains development inputs and data/research/experiments contains matched validation forecasts.
- data/final is a separate directory for the single locked retrospective evaluation. Each test file contains observed outcomes and predicted log returns. latest files contain projections beyond the archive. Projection dates and generation times are distinct.
- In a separate research copy, the development order is study_lock.py, financial.py, check_design.py, network.py, run_research.py, compare.py and economics.py. These steps can replace derived artifacts. Do not run them over an archived experiment.
- All model matrices, purchase simulations, price exports and technical reports containing source data are for private research. No credentials are required for the existing local data.

## Daily alternative data

The device automation **Rarity Labs daily news tone** runs at 7:15 PM New York time. Keep the computer online and the scheduler available. A missed date is a gap. To check the current scheduled sample manually, run the following from rarity-labs.

~~~powershell
.\.venv\Scripts\python.exe collect_tone.py
~~~

On a fresh installation run headline_model.py first to obtain the pinned model. The collector reads 12 spaced GDELT batches per UTC date. It stores hashed document identifiers and scores, discarding headline text. Repeating a complete date skips already processed batches. Inspect the dated JSON in data/alternative. A missing score is unknown. A complete file with two matches is still only a sample of two stories.

No historical social sentiment is inferred from current posts. The separate news series cannot enter a forecast earlier than its recorded availability time. It needs relevance checks and mature prospective outcomes before any claim about predictive value.

## Continue research without changing Experiment A

Run **research_status.py** from rarity-labs to regenerate only the two status documents from saved results, audit metadata and sample counts. It verifies the code, validation and release hashes before writing. No models are trained or scored. The existing interval diagnostics in output/interval_tails.csv are required. Typeset the editable manuscript with **typeset.py** on Windows with Georgia and Segoe UI installed. This refreshes the PDF and page previews only.

**December 18 direction review.** `rarity-labs/output/direction-review.md` checks the revised brief against the code and results. It explains flat forecasts, verifies the prior work and records that the published v2 residual model was weaker than direct learning in development. It also lists what is still open. New tools, all outside Experiment A and the v2 model signature:

- **entities.py** links study products to TCGdex illustrator and Pokédex data as reviewable candidates: `fetch`, then `match`. Review data/prospective/entities/review_sample.csv before creating approved_entities.json.
- **collect_attention.py** stores daily Wikipedia page views per species with first-observed timestamps. Set RARITY_CONTACT (a contact URL or address for Wikimedia's User-Agent policy) before `backfill 2024-01-01` or `daily`.
- **The explorer** shows a *Prospective forecast* panel from the v2 ledger: median, 80% range, chance of a higher quote, optional resampled paths, quote staleness and scored-horizon count. Set RARITY_PORT to serve on another port.
- **The Guide page** (`#guide`) explains the site for new users and reads `/api/status` to report whether the live side is current: last daily build, missed days, the latest run's target dates, how many are scored, and the earliest date a new forecast is possible. Set RARITY_TODAY=YYYY-MM-DD to preview a later date. Nothing is written.

**Keeping the live side current.** The archive never changes, so the explorer, archived projections and Research page work on any date. New daily quotes, the live forecast and its scoring need one daily update, at about the same time each day (TCGCSV posts at about 20:05 UTC):

~~~powershell
.\.venv\Scripts\python.exe daily.py
~~~

daily.py runs prospective.market, then fills any missed day from TCGCSV's dated archive (`/archive/tcgplayer/prices-YYYY-MM-DD.ppmd.7z`, the source of the study history), then prospective.forward and prospective.publication. The prospective modules are unchanged. A recovered build keeps TCGCSV's timestamp, records when it was downloaded and names the archive file as its source. Parsing the December 17 archive reproduced the live December 17 build exactly (45,857 quotes, 15,065 matched, no price differences). Forecasts are never made after the fact. A day missing from the archive too is lost: its outcomes cannot be scored, and because eligibility needs 31 consecutive quotes, no new forecast is possible until 31 days after it. The explorer and collection show quotes collected after the archive; the market index used by *30d vs. market* stops at the archive. The first run in a new month retrains under a new monthly version name. Each run is logged to data/prospective/daily.log.

On this computer the Windows scheduled task **Rarity Labs daily update** runs daily.py with pythonw.exe (no window) at 4:00 PM local time, about an hour after TCGCSV posts. It runs only while you are signed in, starts late if the computer was off or asleep at 4 PM, and needs a network connection. Two double-click files in the QMon folder: **Open Rarity Labs.cmd** starts the site if it is not running (minimized window; close it to stop the site) and opens http://127.0.0.1:8765, and **Update Rarity Labs now.cmd** runs the same update immediately. To change or remove the schedule, open Task Scheduler, or run `Unregister-ScheduledTask -TaskName 'Rarity Labs daily update'`.

**Failure alerts.** After every run daily.py hands the result to `alerts.py`. Copy `rarity-labs/alerts.example.json` to `alerts.local.json`, which git leaves out, and keep the channels you want: a phone push through ntfy, a heartbeat check such as healthchecks.io that also warns when an update never ran, or email. `.venv\Scripts\python.exe alerts.py test` sends a test message. Without the file, nothing is sent.

**Experiment B is an investigation.** The prototype covers six relation types, an out-of-fold residual correction, deduplicated attention and time-delayed propagation. Its tests use synthetic inputs. Illustrator, national identity and generation require external verification. The separate evaluation needs new prices, prospective availability records and an untouched period after development and calibration. Historical sentiment comparisons remain unavailable.

## Sharing

Keep the raw SQLite database, downloads, forecast exports, temporary files and model cache private. Review data rights before distributing derivative data or serving the application externally. No real trading or selling is performed.

**What goes on GitHub.** The repository holds the code, the study protocols and the study locks. Git leaves out the price data and everything built from it (`rarity-labs/data`, `cache`, `output`), the paper (`QMon-paper.md`, which is shared by email), run logs, the Python and Node environments, and settings that belong to one computer. The contact address on the Home page is kept in `rarity-labs/site.local.json`, which git also leaves out: copy `site.example.json` to that name and put your address in it. Without the file, the Home page hides the paper request and the contact line.
