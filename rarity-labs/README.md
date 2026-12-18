# Rarity Labs — historical Pokémon prices

## Current project status

The historical archive and locked retrospective evaluation are complete. Start with the [QMon project README](../README.md) and the [application guide](web/README.md). The full research report, `output/research-status.html`, is generated when the study runs on your own computer, and the manuscript is shared by email on request. Neither is in this repository. For future studies see [Experiment B](extensions/README.md). Historical instructions below document the ingestion and baseline stages. The test period previously described as reserved has been evaluated once. Preserve the archived results and both lock files.

The local preview runs with `.\.venv\Scripts\python.exe server.py` from this folder after installing its dependencies. The [research performance page](http://127.0.0.1:8765/#research) presents validation and test scores. The results show a small seven-day log error reduction against persistence and no established advantage from the added network. The public-facing app is in local preview.

## Full study workflow on Windows

Run these commands from this directory. Use the local Python 3.11 virtual
environment, or create it first using the setup instructions below. The full
workflow uses the standard Windows msvcrt module for exclusive writer locks.

    .\.venv\Scripts\python.exe verify_pilot.py
    .\.venv\Scripts\python.exe -m unittest -v
    .\.venv\Scripts\python.exe backfill.py --workers 5

The third command starts or resumes the entire fixed window, 2024-02-08 to
2026-12-16 inclusive. Only run one copy. The one-command launcher starts
download.py and history.py --follow together and runs audit_history.py --full
after both finish. They can also be run separately. With a pinned catalog,
history.py without --follow imports only available archives. It exits nonzero
for incomplete coverage. The portable extractor uses py7zr. Optionally set
RARITY_7Z to the absolute path of a trusted local 7z.exe for faster extraction.
Both paths verify each selected member's size and CRC.

Check progress from a second terminal with the first command below. Reserve
the second for a stopped or completed writer because its full scans can block
commits. The audit exits nonzero if the requested date range is incomplete.

    .\.venv\Scripts\python.exe audit_history.py
    .\.venv\Scripts\python.exe audit_history.py --full

### Storage and recovery

- The three pilot files stay unchanged. verify_pilot.py checks SQLite integrity,
  references, import counts, numerical validity, all audit fields, and a
  byte-for-byte CSV regeneration. The new database is data/history.sqlite.
  The earlier data/rarity.sqlite commands below are separate pilot examples.
  Do not run those for this study.
- Keep cache/ and data/ together on persistent storage. cache/catalog-build.txt
  pins a single observed catalog. The downloader caches complete files by
  atomic rename, logs responses and retries in cache/downloads.jsonl, and
  respects a cooldown after HTTP 429. It requests only missing files on resume.
  Restore a checksum mismatch from a verified backup before retrying. Never
  clear the archive cache as a routine recovery step.
- Every archive date commits in a single SQLite transaction, including its
  missing-group records. Failed dates are logged in failures and retried on
  restart. A 404 stays missing and appears in the progress report. A crash
  cannot mark a partial date complete. Only a matching archives + checked
  record and matching local checksum allow a date to be skipped.
- Keep raw files private. This workspace may sync through OneDrive. Avoid
  concurrent writes from another computer. Make backups after the writer exits.

### Data dictionary

* sets and cards hold one pinned English category 3 catalog. Metadata can
  change after the quoted date. Catalog fields alone are unsuitable evidence
  that a card was known on any historical date. excluded records code cards
  and products without a number or rarity.
* prices has one row per day, product ID, printing and source. The historical_prices
  view selects the archive only. This is the primary panel. The December 16
  pilot daily snapshot is retained separately even if the same key appears
  in that day's archive. For the pilot rarity filter, restrict research_prices
  to source = 'TCGCSV historical archive'. Require positive observed prices at
  both exact endpoints for log returns. No forward-filling is performed.
* imports tracks per-group status, counts and member SHA-256. group_missing
  indicates that no such member was in the archive, including pre-release
  periods. Zero matched prices can also reflect a fully excluded group.
* archives tracks file hashes, group counts, row totals, extraction time and
  commit time. checked identifies completed reconciliation. unmatched retains
  keys for every excluded or unresolved quote. unmatched_reasons distinguishes
  exclusions, missing IDs and changed group assignments. Raw quote values
  remain in the corresponding immutable archive. No uncertain joins are made.
* data/history.progress.json is a snapshot. data/history.audit.json includes
  date and group coverage, gaps within observed spans, checksums, SQLite
  checks, pilot preservation, null and zero prices, and overlap. A passing
  file-level check does not establish that every card trades every day.

The launcher also runs quality.py at completion. This creates
data/history.quality.md, data/history.quality.json and data/history.variants.csv.
Run quality.py again with the writer stopped after changing cohort.json.
The overrides object maps exact keys such as "12345|Holofoil" to true or
false. The configuration is an initial screen requiring review, especially
for unusual products and vintage printings. A card's current price never
determines eligibility. card_variants stores each archive variant and its
screening decision. study_prices also removes pre-release and undated quotes,
using the current set publication date as a proxy. A snapshot's cutoff is
stored in cohort_version. Use the views for analysis after the final report,
since the writer may ingest further dates between quality snapshots.

## Exploratory analysis and baseline validation

Install requirements-analysis.txt in the same virtual environment. Once the
complete audit passes, run the following commands in this directory.

    .\.venv\Scripts\python.exe -m unittest -v
    .\.venv\Scripts\python.exe analyze.py
    .\.venv\Scripts\python.exe verify_analysis.py

Use analyze.py --wait alongside an active monitor or launcher to wait for
the audit. An incomplete window, failed integrity check, new cohort policy,
or changes to the database since the full audit will block analysis.

Read data/analysis/report.md first. Training summaries end December 31, 2025.
Validation origins start January 1, 2026. Outcomes stop June 30, 2026.
The reader excludes the July–December test window. Forecasts use only
information through each origin. All four rules share a 30-return history
requirement. A separate persistence check covers shorter or interrupted histories.
The primary outcome is the date-weighted mean absolute seven-day log-return
error. The local run.json records model settings, code and output hashes.
The independent verifier reconciles origins and score counts, samples archive
quotes directly, and recalculates a market forecast from raw study rows.

Each validation_*d.parquet file holds one row per origin and eligible
product/printing with a nullable outcome, current dollar price and forecast
log returns. To reconstruct a forecast price multiply current_usd by the
exponential of the model log return. Use product_id plus printing as the
stable key. variant_index is local to this run. All data/ outputs are private.

## Original pilot notes

Private research starter; not an investment tool or a completed research study.
The pilot contains actual TCGCSV data for SV02: Paldea Evolved (group 23120)
on 2024-02-08 (historical archive) and 2026-12-16 (daily snapshot as indicated
by upstream build timestamp). No invented prices. No continuous history yet.
See pilot.audit.json for observed coverage and pilot.csv for the filtered view.

## Setup

Python 3.10+ and network access to tcgcsv.com are required.

    python -m venv .venv
    # activate the environment, then:
    python -m pip install -r requirements.txt

## Run

Start with a small backfill into a separate DB:

    python ingest.py backfill --groups 23120 --start 2024-02-08 --end 2024-02-10
    python ingest.py audit
    python ingest.py export

After inspecting coverage, use the full archive from its documented first day:

    python ingest.py backfill --start 2024-02-08 --end 2026-12-16
    python ingest.py audit
    python ingest.py export

Omit --groups to load all currently cataloged English Pokémon groups. Japan,
graded cards, Cardmarket, PriceCharting, individual sales and sentiment are
intentionally not mixed into this initial import. The full download is several
GB and may take hours. Retain the cache and allow the job to resume; it skips
successful group/day imports and uses already-downloaded immutable archives.
The process downloads current catalog metadata for matching, so a historical
product absent from today's catalog may not match. Unmatched price rows include
non-card products such as sealed boxes; investigate them before reporting
coverage. Current metadata is not a point-in-time historic catalog.

For updates, schedule the following once daily after TCGCSV's build around
20 UTC (for example 22 UTC with a scheduler on a persistent host):

    python ingest.py daily
    python ingest.py audit

Keep the database and cache on persistent storage, not ephemeral CI runners.
If scheduling via GitHub Actions, use persistent object storage for cache and
a private DB; do not commit the raw price history each day.

## Data format

SQLite tables: sets, cards, prices, imports. research_prices is a preliminary
rarity-filtered view; it excludes Common, Uncommon, Code Card, Energy and
accepts Rare only when printing contains holo. All catalog cards with a rarity
and collector number are retained separately. Review the filter for vintage,
promo, holo-only listings encoded as Normal, and any additional rarity names.
The export includes source, date, product ID, printing, set, collector number,
rarity and market/low/mid/high/direct-low values. Values are USD source
snapshots, not necessarily individual completed sales or condition-specific
quotes. Null is kept as null; missing dates are not filled. Historical archive
and daily snapshot have separate source labels and can overlap; choose one
according to a predeclared priority rule when constructing model panels.

## Source provenance and rights

- https://tcgcsv.com/faq (archive from 2024-02-08)
- https://tcgcsv.com/docs (usage, rate, caching guidelines)
- https://tcgcsv.com/last-updated.txt (source build date)
- https://tcgcsv.com/tcgplayer/3/groups (English Pokémon catalog)
- https://tcgcsv.com/archive/tcgplayer/prices-2024-02-08.ppmd.7z (pilot archive)
- https://tcgcsv.com/tcgplayer/3/23120/products (pilot metadata)
- https://tcgcsv.com/tcgplayer/3/23120/prices (pilot current prices)

Do not publish the sample or full data to GitHub or sell or publicly serve
upstream data without checking both the data provider's and underlying
marketplace's terms and obtaining any necessary permissions. Public access
to data is not proof of redistribution rights. Publish your original importer,
schema, tests, methodology and authorized sample/derived results instead.
Keep raw files, sqlite databases and exports private by default.

## Codex implementation tasks after this pilot

1. Audit source availability, extraction time, exact day coverage, unmatched
   historical product IDs, rarity mapping and source freshness. Write a
   data-dictionary and a point-in-time-safe training cohort.
2. Run an incremental, resumable full history import from 2024-02-08 on a
   persistent machine; log exceptions and audit missing archive days.
3. Add offline fixtures and automated tests. Add source time checks, retry
   metrics, archive file checksums (including full archive), and report
   duplicate source-day observations. Preserve immutable raw archives.
4. Add PostgreSQL/Parquet export, if needed for full scale. Do not combine
   sources as if they were the same market price or interpolate missing rows
   to create fictitious historical training targets.
5. Investigate earlier monthly PriceCharting history separately:
   https://www.kaggle.com/datasets/davidkim2003/pokemon-pricecharting-historic-data
   Confirm dataset licensing and original source permissions before obtaining
   or redistributing; use it for a distinct long-horizon experiment if allowed.
6. Separately implement permitted time-stamped official news and sentiment
   collection. Store publish time, first observed time, source, mapped entity,
   confidence, and event type. Do not claim past sentiment if it was not
   actually available at the forecast cutoff.
7. Validate persistence baseline, price-only stochastic models, event-augmented
   models and graph-based models using chronological walk-forward splits.
   Test actual sale outcomes only when properly matched sales and fees exist.
8. Build the website only after price coverage and data rights are verified.
   Include an abstract, methodology summary, reproducible evaluation,
   uncertainty bounds, data provenance and a research-paper contact form.
