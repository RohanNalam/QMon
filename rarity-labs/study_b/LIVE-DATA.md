# Live alternative data: what may be collected and how (Study B, items 7 and 8)

Three different things, never merged into one "buzz" number:

- Attention: how much people look or talk (page views, article counts, search interest, video views,
  post counts).
- Sentiment: the tone of what they say.
- Purchase intention: stated plans to buy or sell. General sentiment models do not measure it.

study_b/signals.py defines each signal with its family, level (market, species, card), source, terms and
availability rule, and writes separate tables. A sentiment value resting on fewer than 20 documents is
withheld.

## Sources

| source | family | status | what the owner must do | terms to respect |
|---|---|---|---|---|
| Wikimedia page views | attention (species) | collecting; 22 of 963 articles backfilled | set RARITY_CONTACT before large runs | CC0 data; User-Agent with contact |
| GDELT 2.1 GKG | attention (article count) and sentiment (tone) | collecting daily | nothing | open data, cite GDELT |
| Local headline model | sentiment | collecting; general-domain model | nothing; validate on card headlines before use | model licence; titles are not stored |
| Google Trends API | attention (search) | not started | apply for alpha access | Google's API terms; access by application |
| YouTube Data API | attention (videos, views); comment tone only if approved | not started | create a Google Cloud project and API key | stored API data refreshed or deleted within 30 days; longer-lived derived metrics need approval |
| Reddit Data API | attention, sentiment, intention from posts | not started | request approval (research access) | approval required; keep only what the approved use needs |
| Bluesky public stream | attention, sentiment, intention from posts | not started | decide whether to use it | apply deletion events; public does not mean free of rights |
| TCGplayer listings or sales | intention (market depth) | not started | needs TCGplayer permission | no scraping |

The terms above were checked in December 2026 from the providers' pages and secondary reports; read the
current terms before collecting, because several (Reddit in particular) changed during 2025 and 2026.

## Collection rules

- No accounts or keys are created by the code; the owner creates them and stores them outside the
  repository (environment variables or a git-ignored settings file).
- Store counts and scores, not text. Where a score needs text, score it in memory and keep only the score,
  the model revision and a hash of the document.
- Keep the first time each value was observed. Backfilled values are flagged and used only with a
  publication lag.
- Apply deletions: if a source reports that a post was deleted, delete what was derived from it where the
  terms require.
- Nothing collected here is shown on the public site per person, and nothing is redistributed.

## Purchase intention

A rule or classifier for "want to buy / selling" posts needs a labelled sample (for example 500 posts,
labelled by two people, with agreement reported) before it can be used. Until then purchase intention is
not measured.
