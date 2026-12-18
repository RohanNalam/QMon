# Putting Rarity Labs online

This guide moves the website and the daily update from your Windows computer to a rented Linux server, with your own domain and HTTPS. Follow it top to bottom. Where you see `example.com`, use your domain. Where you see `SERVER`, use your server's IP address.

> **Before anyone else can see it:** TCGplayer's terms require its written permission before a public site shows its prices or card pictures. You can do every step below now, but keep the password lock in step 7 turned on until TCGplayer says yes.

## What you need

| Item | Notes |
|---|---|
| A Linux server | Ubuntu 24.04 LTS, 2 CPUs, 8 GB of memory, 80 GB of disk. Any provider with a monthly virtual server works (for example Hetzner, DigitalOcean, Linode/Akamai or Vultr). The monthly model refit is the heaviest job; it hasn't been measured on 4 GB, so 8 GB is the safe choice. Turn on the provider's automatic backups. |
| A domain name | From any registrar. |
| About 15 GB to upload | The `data` folder (about 14 GB) plus the saved product catalog. |

How it fits together: **Caddy** answers on the internet, handles HTTPS and passes requests to **server.py**, which only listens inside the server. A **systemd timer** runs **daily.py** at 4 PM New York time, as the Windows scheduled task does now.

## 1. Point the domain at the server

At your domain registrar, add two DNS records pointing to the server's IP address: an `A` record for `example.com` and one for `www.example.com`. They can take up to an hour to work.

## 2. Log in and install the software

From PowerShell on your computer:

```powershell
ssh root@SERVER
```

Then on the server:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-venv python3-pip git nodejs npm
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
```

Install Caddy by following the Debian/Ubuntu steps at https://caddyserver.com/docs/install. It then runs as a service on its own.

## 3. Get the code

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin rarity
sudo mkdir /srv/rarity && sudo chown rarity:rarity /srv/rarity
sudo -u rarity git clone https://github.com/RohanNalam/QMon.git /srv/rarity
cd /srv/rarity/rarity-labs
sudo -u rarity python3 -m venv .venv
sudo -u rarity .venv/bin/pip install -r requirements-site.txt
sudo -u rarity npm ci --prefix web --ignore-scripts --no-audit --no-fund
```

If the repository is private, GitHub will ask for a username and a personal access token instead of a password.

## 4. Move the data and the daily update over

Only one computer may run the daily update. Two would write two different live records. So do this right after a 4 PM update has finished on your PC.

On your PC, open PowerShell in your `rarity-labs` folder: in File Explorer, open the folder, type `powershell` in the address bar and press Enter. Stop the Windows task and pack the data into one file:

```powershell
Disable-ScheduledTask -TaskName 'Rarity Labs daily update'
```
```powershell
tar -cf "$HOME\rarity-data.tar" data cache/catalog cache/catalog-build.txt
```
```powershell
scp "$HOME\rarity-data.tar" site.local.json root@SERVER:/root/
```

The upload is about 14 GB and can take a while. Then on the server:

```bash
sudo tar -xf /root/rarity-data.tar -C /srv/rarity/rarity-labs
sudo mv /root/site.local.json /srv/rarity/rarity-labs/
sudo chown -R rarity:rarity /srv/rarity
rm /root/rarity-data.tar
```

## 5. Set up failure alerts

Copy `alerts.example.json` to `alerts.local.json` and keep only the channels you want (see the top of `alerts.py`). The simplest is **ntfy**: install the ntfy app on your phone, subscribe to a long random topic name, and put the same name in the file.

```bash
cd /srv/rarity/rarity-labs
sudo -u rarity cp alerts.example.json alerts.local.json
sudo -u rarity nano alerts.local.json
sudo -u rarity .venv/bin/python alerts.py test
```

The test sends one message to each channel. For a warning when an update never runs at all (not just when one fails), add a free check at healthchecks.io: choose a daily period with a few hours' grace and put its ping URL in `heartbeat_url`.

## 6. Start the website and the daily timer

```bash
cd /srv/rarity/rarity-labs
sudo cp deploy/rarity-site.service deploy/rarity-daily.service deploy/rarity-daily.timer /etc/systemd/system/
sudo nano /etc/systemd/system/rarity-site.service      # set RARITY_PUBLIC_HOSTS=example.com
sudo systemctl daemon-reload
sudo systemctl enable --now rarity-site rarity-daily.timer
```

## 7. Turn on HTTPS, with the password lock

```bash
sudo cp /srv/rarity/rarity-labs/deploy/Caddyfile /etc/caddy/Caddyfile
caddy hash-password                                     # type a password; copy the long result
sudo nano /etc/caddy/Caddyfile                          # set your domain, remove the # from the three basic_auth lines, paste the hash
sudo systemctl reload caddy
```

Open https://example.com. Your browser asks for the name `preview` and the password you chose. Caddy older than version 2.8 spells the setting `basicauth`.

Once TCGplayer has agreed, put the `#` back in front of the three `basic_auth` lines and run `sudo systemctl reload caddy` to open the site to everyone.

## 8. Check it

```bash
systemctl status rarity-site --no-pager
systemctl list-timers rarity-daily.timer --no-pager
sudo systemctl start rarity-daily                       # one update now, to see that it works
tail -n 20 /srv/rarity/rarity-labs/data/prospective/daily.log
```

The Guide page's "Is it up to date?" box should show the newest day.

## Day to day

- **Update the code** after you push changes to GitHub:
  ```bash
  cd /srv/rarity && sudo -u rarity git pull && sudo systemctl restart rarity-site
  ```
- **Change your contact address or abstract link:** edit `/srv/rarity/rarity-labs/site.local.json`. The site reads it on every visit, so no restart is needed.
- **Back up `data/prospective`.** It holds the live forecasts and their scores, and they can't be recreated after the fact. Keep the provider's automatic backups on.
- **Privacy:** server.py keeps no request log, and Caddy keeps none unless you add a `log` line to the Caddyfile. Visitors' collections and alerts stay in their own browsers.
- **Moving the update back to your PC:** stop the timer with `sudo systemctl disable --now rarity-daily.timer`, copy `data/prospective` back, and turn the Windows task on again with `Enable-ScheduledTask -TaskName 'Rarity Labs daily update'`.
