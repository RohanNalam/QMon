"""Items 7 and 8: keep attention, sentiment and purchase intention apart.

Attention is how much people look at or talk about something (page views, article counts, search volume,
video views). Sentiment is the tone of what they say (positive or negative). Purchase intention is a stated
plan to buy or sell. The three move differently: a crash in a card's price can raise attention while
sentiment falls, so one number for "buzz" would mix opposite signals.

This module defines each signal once, with its family, unit, level, availability rule and terms, and builds
separate daily tables from the stores the collectors already write. It never mixes families in one column,
and it withholds a sentiment value when it rests on too few documents.

    .venv\\Scripts\\python.exe -m study_b.signals
"""
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))
from review.common import OUT, write_csv, write_text, md_table      # noqa: E402

ALT = ROOT/'data/alternative'
MIN_DOCUMENTS = 20          # below this a daily tone average is reported as missing, not as a value

SIGNALS = [
    dict(name='wiki_views', family='attention', level='species', unit='page views per day (human users)',
         source='Wikimedia pageviews API', terms='CC0 data; User-Agent with contact required (RARITY_CONTACT)',
         availability='prospective rows from first_observed_utc; backfilled rows only for days <= origin - 2',
         status='collecting (22 of 963 articles backfilled)'),
    dict(name='news_count', family='attention', level='market', unit='matching GKG documents per day',
         source='GDELT 2.1 English GKG', terms='open, citation requested', availability='batch timestamp',
         status='collecting from 2026-12-17'),
    dict(name='news_tone', family='sentiment', level='market', unit='mean GKG document tone',
         source='GDELT 2.1 English GKG', terms='open, citation requested', availability='batch timestamp',
         status=f'collecting; withheld on days with fewer than {MIN_DOCUMENTS} documents'),
    dict(name='headline_polarity', family='sentiment', level='market', unit='mean positive probability',
         source='local SST-2 DistilBERT on GKG titles (text not stored)', terms='Apache-2.0 model',
         availability='batch timestamp', status='collecting; general-domain model, not validated on card news'),
    dict(name='search_interest', family='attention', level='species or card name', unit='Google Trends index',
         source='Google Trends API (alpha)', terms='access by application', availability='to be defined',
         status='not started: needs the owner to apply'),
    dict(name='video_activity', family='attention', level='species or card name',
         unit='new videos and view counts mentioning a name', source='YouTube Data API',
         terms='API key; stored API data refreshed or deleted within 30 days; derived metrics kept longer only '
               'with approval', availability='to be defined', status='not started: needs the owner\'s API key'),
    dict(name='discussion_count', family='attention', level='species or card name', unit='posts per day',
         source='Reddit Data API or Bluesky public stream', terms='Reddit: approval required; Bluesky: honour '
         'deletion events', availability='to be defined', status='not started: needs approval or a decision'),
    dict(name='discussion_tone', family='sentiment', level='species or card name', unit='mean polarity',
         source='same posts, scored locally, text not kept', terms='as above', availability='to be defined',
         status='not started'),
    dict(name='buy_sell_intent', family='intention', level='card name',
         unit='share of posts stating a plan to buy or sell', source='same posts, rule or classifier scored '
         'locally', terms='as above', availability='to be defined',
         status='not started: needs a labelled sample before use'),
]


def connect(name):
    path = ALT/name
    return sqlite3.connect('file:'+path.as_posix()+'?mode=ro', uri=True) if path.exists() else None


def attention_table():
    rows = []
    db = connect('attention.sqlite')
    if db:
        for title, day, views, backfilled in db.execute('SELECT title, day, views, backfilled FROM views'):
            rows.append(dict(day=day, signal='wiki_views', key=title, value=views,
                             origin='backfilled' if backfilled else 'prospective'))
    db = connect('daily.sqlite')
    if db:
        for day, n in db.execute('SELECT day, COUNT(*) FROM matches GROUP BY day'):
            rows.append(dict(day=day, signal='news_count', key='market', value=n, origin='prospective'))
    return rows


def sentiment_table():
    rows = []
    db = connect('daily.sqlite')
    if not db:
        return rows
    tone = defaultdict(list)
    for day, value in db.execute('SELECT day, tone FROM matches'):
        tone[day].append(value)
    head = defaultdict(list)
    for day, value in db.execute('SELECT day, score FROM headline_scores'):
        head[day].append(value)
    for name, table in [('news_tone', tone), ('headline_polarity', head)]:
        for day, values in sorted(table.items()):
            enough = len(values) >= MIN_DOCUMENTS
            rows.append(dict(day=day, signal=name, key='market', documents=len(values),
                             value=round(sum(values)/len(values), 4) if enough else '',
                             note='' if enough else f'withheld: fewer than {MIN_DOCUMENTS} documents'))
    return rows


def main():
    attention, sentiment = attention_table(), sentiment_table()
    write_csv(OUT/'signals-attention.csv', attention)
    write_csv(OUT/'signals-sentiment.csv', sentiment)
    by = defaultdict(lambda: dict(rows=0, first='', last='', backfilled=0))
    for r in attention:
        b = by[r['signal']]
        b['rows'] += 1
        b['first'] = min(b['first'] or r['day'], r['day'])
        b['last'] = max(b['last'], r['day'])
        b['backfilled'] += r['origin'] == 'backfilled'
    coverage = [dict(signal=k, **v) for k, v in by.items()]
    text = f"""# Attention, sentiment and intention, kept apart (Study B, items 7 and 8)

Signal definitions (study_b/signals.py):

{md_table(SIGNALS, ['name', 'family', 'level', 'source', 'status'])}
Attention coverage now:

{md_table(coverage) if coverage else 'none'}
Sentiment days now: {len(sentiment)} rows; withheld for too few documents: {sum(not r['value'] for r in sentiment)}.

Purchase intention: nothing is collected yet. It needs discussion text and a labelled sample to check that a
rule or classifier finds stated plans to buy or sell; general sentiment models do not measure it.

Rules: each family stays in its own columns; a model may use attention and sentiment together only as
separate inputs, so the contribution of each can be tested; sentiment is reported with its document count; and
backfilled attention is reported apart from attention observed on the day.
"""
    write_text(OUT/'signals.md', text)
    print(text)


if __name__ == '__main__':
    main()
