# Rarity Labs · application and API

Run from the parent rarity-labs directory in PowerShell. This local preview requires the completed study database, saved projections, report assets and virtual environment. Install the pinned Apache ECharts dependency once with npm. For the already running preview, open [Explorer](http://127.0.0.1:8765/) directly.

~~~powershell
npm.cmd ci --prefix web --ignore-scripts --no-fund --no-audit
.\.venv\Scripts\python.exe server.py
~~~

The preview reads the selected market quote from the TCGCSV historical archive, excludes pilot rows and starts at the catalog release date or first archive date. The ID in a URL is the numeric variant index in data/final/variants.csv. The pair (product ID, printing) is the underlying catalog identity. The same study ID is valid only for the archived dataset. The database connection uses mode=ro.

| Local GET endpoint | What it returns |
|---|---|
| [/api/search?q=SWSH261](http://127.0.0.1:8765/api/search?q=SWSH261) | Up to 40 matching study printings with names, numbers, sets and finishes |
| [/api/card?id=10662](http://127.0.0.1:8765/api/card?id=10662) | Printing metadata, other eligible finishes, history, events, separate projections and version identifiers |
| [/api/basket?ids=10662](http://127.0.0.1:8765/api/basket?ids=10662) | Up to 100 comma-separated IDs, cutoff price, prior-week quote and projections |
| [/api/research](http://127.0.0.1:8765/api/research) | Model names, run and dataset hashes, development and test scores, test intervals, paired contrasts and simulations |
| [/report](http://127.0.0.1:8765/report) and [/paper](http://127.0.0.1:8765/paper) | Model reference and PDF manuscript |

The common history envelope records currency, variant, source, cutoff, dataset and model version. Each history tuple contains ISO calendar day, USD price or null and the geometric market index. Dates have no intraday meaning. Missing prices stay null. Projection records carry horizon, anchor amount, target date and generation time in UTC. The values dictionary uses the stored model identifiers with price = anchor × exp(predicted log return). Only RHM includes lower80 and upper80. Ineligible printings return an empty forecast list. No model is fitted during a request.

SMA uses a consecutive calendar window. EMA 14 restarts at the first valid observation after a gap. Bollinger bands span two population standard deviations around the 20-day simple mean. Relative performance is the ratio of the card and market 30-day gross changes minus one. Volatility is the population standard deviation of 30 daily log changes. Event diamonds indicate selected official notices or releases. The timeline shows exact seven-day changes with external source links. These movements do not imply causation.

The chart uses real dated observations, five discrete modeled horizons and connecting segments. It has light and dark modes, wheel and touch navigation, a second comparison series, an optional secondary panel and SVG or high-resolution PNG exports. The CSV includes all observed historical prices plus selected forecast models up to the chosen horizon. The print command opens the browser print flow where supported.

Use the same browser profile and origin to recover a collection. Quantities, cost basis and thresholds are kept in local storage. Searches and selected variant IDs reach the local server, whose normal request logs can include those URLs. There are no credentials, real transactions or outbound alerts. The same-device server is a development preview. Keep it on loopback. Before public deployment, review display and export rights, use a distribution-approved data source, implement hosted storage and consent if syncing collections, plan prospective updates and monitor availability. Do not expose the raw private files.
