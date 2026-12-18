"""Tell the site's owner when the daily update fails.

Settings live in alerts.local.json next to this file. Git leaves that file out, so passwords and
private addresses never reach GitHub. Every channel is optional; with no file, nothing is sent.
Copy alerts.example.json to alerts.local.json and fill in the channels you want:

  ntfy_topic     A push notification to your phone or browser through ntfy.sh (free, no account).
                 Install the ntfy app, subscribe to the same topic, and pick a long random topic
                 name: anyone who knows it can read the messages.
  heartbeat_url  A healthchecks.io-style check URL. It is pinged after every successful update and
                 <url>/fail after a failed one, so the service can also warn you when an update
                 never ran at all, for example because the computer was off.
  email          Email through your mail provider's SMTP server. For Gmail, turn on 2-step
                 verification and create an app password; never use your normal password.

Messages say only which steps failed and on which day. Check that it works:

    .venv\\Scripts\\python.exe alerts.py test
"""
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
import smtplib
import sys
import urllib.request

SETTINGS = Path(__file__).resolve().parent/'alerts.local.json'
TIMEOUT = 20
UA = 'RarityLabsAlerts/1.0'


def _web_url(url):
    """https, or plain http only to this computer (used by the tests)."""
    parts = urlsplit(url)
    return parts.scheme == 'https' and bool(parts.netloc) or (
        parts.scheme == 'http' and parts.hostname in ('127.0.0.1', 'localhost'))


def load(path=None):
    """Validated settings. Anything malformed is dropped rather than half-used."""
    try:
        raw = json.loads((path or SETTINGS).read_text(encoding='utf-8-sig'))   # utf-8-sig: Windows PowerShell adds a BOM
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    topic = str(raw.get('ntfy_topic', '')).strip()
    server = str(raw.get('ntfy_server', 'https://ntfy.sh')).strip().rstrip('/')
    if re.fullmatch(r'[A-Za-z0-9_-]{8,64}', topic) and _web_url(server):
        out['ntfy'] = f'{server}/{topic}'
    beat = str(raw.get('heartbeat_url', '')).strip().rstrip('/')
    if beat and _web_url(beat):
        out['heartbeat'] = beat
    mail = raw.get('email')
    if isinstance(mail, dict) and all(str(mail.get(k, '')).strip() for k in ('smtp_host', 'username', 'password', 'to')):
        out['email'] = dict(host=str(mail['smtp_host']).strip(), port=int(mail.get('smtp_port', 587)),
                            username=str(mail['username']).strip(), password=str(mail['password']),
                            to=str(mail['to']).strip())
    return out


def _get(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={'User-Agent': UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        r.read()


def _email(cfg, subject, body):
    msg = EmailMessage()
    msg['Subject'], msg['From'], msg['To'] = subject, cfg['username'], cfg['to']
    msg.set_content(body)
    if cfg['port'] == 465:
        with smtplib.SMTP_SSL(cfg['host'], 465, timeout=TIMEOUT) as s:
            s.login(cfg['username'], cfg['password'])
            s.send_message(msg)
    else:
        with smtplib.SMTP(cfg['host'], cfg['port'], timeout=TIMEOUT) as s:
            s.starttls()
            s.login(cfg['username'], cfg['password'])
            s.send_message(msg)


def report(ok, day, failed=(), settings=None, log=print):
    """Ping the heartbeat after every run; push and email only when something failed.
    Never raises: a broken alert channel must not break the update. Returns the channels reached."""
    cfg = load() if settings is None else settings
    sent = []
    subject = 'Rarity Labs daily update failed'
    body = (f'The daily update on {day} did not finish. Failed steps: {", ".join(failed) or "unknown"}. '
            'Details are in data/prospective/daily.log. The next run retries automatically.')
    jobs = []
    if 'heartbeat' in cfg:
        jobs.append(('heartbeat', lambda: _get(cfg['heartbeat'] + ('' if ok else '/fail'), data=b'' if ok else body.encode())))
    if not ok and 'ntfy' in cfg:
        jobs.append(('ntfy', lambda: _get(cfg['ntfy'], data=body.encode(),
                                          headers={'Title': subject, 'Priority': 'high', 'Tags': 'warning'})))
    if not ok and 'email' in cfg:
        jobs.append(('email', lambda: _email(cfg['email'], subject, body)))
    for name, send in jobs:
        try:
            send()
            sent.append(name)
        except Exception as exc:
            log(f'alert via {name} not sent: {type(exc).__name__}')
    return sent


def main(argv):
    if argv[1:] != ['test']:
        print(__doc__)
        return 2
    cfg = load()
    if not cfg:
        print(f'No usable settings in {SETTINGS.name}. Copy alerts.example.json to that name and fill it in.')
        return 1
    print('Configured:', ', '.join(cfg))
    sent = report(False, 'TEST', ['none, this is a test message'], cfg)
    if 'heartbeat' in cfg:
        report(True, 'TEST', settings={'heartbeat': cfg['heartbeat']})   # leave the check in a healthy state
    print('Reached:', ', '.join(sent) or 'nothing')
    return 0 if len(sent) == len(cfg) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
