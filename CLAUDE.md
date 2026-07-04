# CRU Monitor

Periodic monitoring of the Polish **Centralny Rejestr Umów** (CRU) public
agreements register, with Telegram notifications for new agreements
matching configurable filters.

Uses the public, unofficial JSON API at `rejestrumow.gov.pl/api-dp/v1`
(no API key needed). See the background write-up:
[Publiczne API do CRU](https://pawel.rosol.pl/2026/07/01/publiczne-api-do-cru-centralny-rejestr-umow.html).

Since it's an undocumented endpoint, the request shape may change without
notice — if checks start failing, verify the API still behaves as
described there.

## Features

- Configurable filters (NIP, przedmiotUmowy, regon, nazwa — AND within a
  filter, OR across filters) in `filters.yaml`
- One CSV file per filter under `data/`, appended incrementally, deduped
  by agreement ID
- Incremental polling via `dataZmianyOd`, so each run only queries
  agreements changed since the last successful check (with a
  configurable overlap window)
- Client-side re-verification of text-field matches, since the search
  filter is undocumented
- Telegram notifications for new matches
- `--once` mode for cron/testing, or a built-in interval loop
- Business-hours scheduling: by default the interval loop only checks
  during administration office hours (Mon–Fri, 08:00–18:00 Europe/Warsaw),
  skipping weekends and Polish public holidays

## Quick Start

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp filters.yaml.example filters.yaml
cp config.ini.example config.ini
# edit config.ini with your Telegram bot token and chat id

python periodic_checker.py --once --verbose
```

Run continuously (checks every 30 minutes by default):

```bash
python periodic_checker.py
```

## Configuration

### `filters.yaml`

Each filter is a named search. Criteria within a filter are combined
with AND; each filter is checked independently, so any matching filter
triggers its own notification (OR across filters). See
`filters.yaml.example` for the initial set of filters and supported
criteria fields.

### `config.ini`

Telegram credentials and run settings (interval, overlap window, data
directory, page size). See `config.ini.example`.

The `[schedule]` section limits the interval loop to office hours so the
checker isn't hammering the API overnight. Outside the configured window
it sleeps until the next opening. Weekends and Polish public holidays
(including movable feasts like Easter Monday and Corpus Christi, via the
optional `holidays` package) are skipped. Set `enabled = false` to check
around the clock. This applies only to the interval loop, not `--once`.

## Data

Matches are stored in `data/<filter-name>.csv` with columns: idUmowy,
nazwa, regon, strony_nip, dataZawarciaUmowy, dataZakonczeniaUmowy,
dataPublikacji, wartoscPrzedmiotuUmowy, przedmiotUmowy, statusUmowy,
first_seen_at.

`data/state.json` tracks the last successful check per filter (used for
incremental `dataZmianyOd` queries) — don't edit by hand.

## Testing

```bash
pip install -r requirements.txt
pytest
```

## Deployment

### systemd

```bash
sudo cp cru-checker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cru-checker
```

### Cron

```bash
*/30 * * * * cd /path/to/cru && venv/bin/python periodic_checker.py --once >> /var/log/cru-checker.log 2>&1
```

## Adding filters

Add an entry to `filters.yaml` with any combination of `nip`, `regon`,
`nazwa`, `przedmiotUmowy` under `criteria`. A new filter starts with no
history, so its first run scans the whole register for that criteria
(no `dataZmianyOd` yet) — expect a larger first CSV/notification batch
for broad filters.

## Code layout

- `cru_monitor/client.py` — CRU API client (search + detail lookups, rate limiting)
- `cru_monitor/checker.py` — orchestrates per-filter checks and match re-verification
- `cru_monitor/config.py` — loads `filters.yaml` and `config.ini`
- `cru_monitor/schedule.py` — business-hours gating (`BusinessHours`, `ScheduleConfig`)
- `cru_monitor/storage.py` — per-filter CSV store
- `cru_monitor/telegram_notifier.py` — Telegram notifications
- `periodic_checker.py` — CLI entry point / interval loop

## Conventions for Claude Code

- **Commit messages: do not add Claude/Anthropic as a co-author or
  otherwise mention Claude, Claude Code, or AI authorship.** Omit any
  `Co-Authored-By: Claude ...` trailer and any "Generated with Claude
  Code" line. Commits should be authored by the repo's git user only.
- Only commit or push when explicitly asked.
- Run `pytest` before committing changes to `cru_monitor/` or
  `periodic_checker.py`.
