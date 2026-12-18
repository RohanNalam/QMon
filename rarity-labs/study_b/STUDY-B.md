# Study A and Study B

## Study A: the completed retrospective test (final, unchanged)

Study A is the walk-forward test of July 1 to December 16, 2026 described in QMon-paper.md. Its design,
code, predictions and results are final:

- study.lock.json and confirmatory.lock.json stay as they are; `study_lock.verify_seal()` must pass.
- data/final, data/research and QMon-paper.md are never rewritten. Errors found later are listed as
  errata next to the paper (output/review/corrections.md), not edited into it.
- Its negative results stay reported as they are: the relationship network and the event pulses did not
  improve the seven-day forecast, the hybrid put almost all of its weight on one tree model, and residual
  RHM v2 trailed direct learning on development data.

Study A answers one question: under the locked design, did the proposed models beat simple benchmarks on
dates they had not seen? Nothing in Study B changes that answer.

## Study B: exploratory extensions (development now, prospective later)

Study B asks why the proposed methods underperformed and whether better collectible-specific information
adds predictive value. It is labelled Study B everywhere: in code (study_b/, review/), outputs
(output/review/), the website and any write-up.

Two phases:

1. Development (now). Diagnostics and new features on data that has already been examined: the archive
   from February 2024 to June 2026 and, where stated, the Study A period as a retrospective holdout.
   Results generate hypotheses. They are never described as confirmation and never as Study A results.
2. Prospective test (later). Hypotheses fixed in a written, hashed protocol before any new date is scored,
   then tested only on dates after that lock.

Rules for both phases:

- No Study A file is edited. New code goes in new files; the v2 model files (prospective/features.py,
  learning.py, forward.py, publication.py) keep their hash, because the live model version depends on it.
- A model change after the lock is a new model version and restarts its test clock.
- Every external source is used within its terms (see LIVE-DATA.md) and treated as untrusted data.
- Attention, sentiment and purchase intention are separate signals (study_b/signals.py).
- Results built from TCGplayer prices stay out of the public repository (output/ is git-ignored).

## Prospective schedule (replaces the 720-day plan)

The earlier plan reserved 540 days of new data for feature history, training, selection and calibration
before a 180-day test. Most Study B inputs can be rebuilt from the archive (prices, metadata, relations,
dated events, Wikimedia page views with a publication lag), so models can be trained and selected on the
archive and new data is needed only to test them. The test length comes from Study A's own day-to-day
variability (study_b/milestones.py, output/review/milestones.md): differences of about 2 skill points at 7
days need about 133 days including the Holm floor of nine 14-day blocks; 30-day forecasts need about 300
days because their blocks must be 30 days long. Differences of the size Study A measured for the network
at 7 days would need many years, so they are tested on the exposed cases instead of the average.

Track 1, inputs available from the archive. Day D is the first day after the protocol lock with complete
inputs and logged predictions.

| milestone | day | what happens |
|---|---|---|
| Lock | before D | protocol, hypotheses, code hashes and data receipts written and hashed |
| M1 operations | D+30 | coverage, missing days, receipts and alert log only; no accuracy is computed |
| M2 preliminary | D+133 | 1- and 7-day primary contrasts, labelled preliminary; no model changes follow from it |
| M3 preliminary | D+200 | adds half-size effects at 1 and 7 days and the exposed-case event contrasts |
| Confirmatory | D+365 | all registered hypotheses at all horizons, Holm-adjusted; one analysis, run once |

A year also spans a full release cycle (four main expansions) and one holiday season.

Track 2, inputs that exist only going forward (discussion, video, purchase intention, prospective
attention). Collection starts on day C. These inputs cannot enter a model until 180 days of history exist
(training C to C+179), then follow the same milestones from their own D2 = C+180.

Never move D, D2 or a milestone because of results. Missing days are recorded, not filled.

## Candidate hypotheses from development (to be fixed at the lock)

Each is stated before testing, with its parameters copied from output/review at the lock:

1. Price-history models beat persistence at 7 and 30 days (Study A's main positive result, repeated on new
   dates).
2. A direct learner with persistence as its default beats residual RHM v2 at 1 and 7 days.
3. Combined relation layers improve 30-day forecasts over price and metadata inputs alone.
4. Announcement exposure by name predicts a slow positive drift for the named printings, scored on those
   printings only, against a pre-announcement trend control.
5. A release predicts a response of at most about one week in related older printings, with quote-update
   frequency as a control.
6. Attention and sentiment, entered separately, improve forecasts for the cards they cover beyond price
   history (Track 2).

Hypotheses 3 to 6 may fail. A failure is reported as a result.
