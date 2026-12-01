# Shotboard Auto — NHL shots-on-goal dashboard

A working **source-code package**, designed to turn Shotboard into a fully automated NHL research dashboard. A scheduled importer downloads verified records from public NHL website feeds, retains the observations in a persistent snapshot, and publishes a mobile-ready player explorer. **You do not enter or refresh statistics.**

**Deployment note:** This is a source package for a separate GitHub Pages deployment; it does not modify the earlier `shotboard-nhl-au.ant-uls.chatgpt.site` project. It publishes no placeholder or fabricated NHL results. The first GitHub Actions run must complete a real import on an internet-capable runner before the dashboard shows player statistics.

## What it does

- Fetches player lists for **all 32 NHL teams**, including skaters on historical rosters from the previous two regular seasons.
- Fetches real player **regular-season game logs** from `api-web.nhle.com`; preserves zero-shot games, time on ice, opponent, location, and game date.
- Imports full current-season daily box-score summaries to calculate **shots allowed by opponent** using actual final team SOG (not estimates).
- Retrieves each team's next scheduled game.
- Calculates real hit rates for **1+, 2+, 3+, 4+, 5+, 6+ SOG** for last 5, 10, 20, season, home, or away.
- Saves watchlist stars locally in your browser. Includes sortable player table, game-by-game chart, all-skater search and previous-season detail logs.
- Retains previous good records if the upstream feed fails. Flags stale or partial imports.
- Uses a date-aware schedule: **7:17 AM America/New_York, every day** (including daylight saving time). Actual run time can vary because of GitHub scheduling.

## Architecture

- `shotboard/ingest.py`: standard-library Python ingestion, finite retries, schema validation, and atomic JSON persistence.
- `data/state.json`: internal sync cache (generated automatically; the repository and published statistics are public).
- `data/index.json`: frontend player catalog, current-season logs, team shots-allowed, and upcoming matchups.
- `data/players/{nhl_id}.json`: full three-season per-player game logs, fetched on demand from the static website.
- `web/`: self-contained responsive dashboard, no build dependencies or paid browser API.
- `.github/workflows/shotboard.yml`: tests → NHL import → commit snapshot → deploy public website automatically.
- `tests/`: unit and integration tests using explicitly synthetic fixtures, never published as real NHL statistics.

## Installation and operation

The repository is public, so the source code and published statistics are publicly visible. Do not add credentials, personal data, or private notes. GitHub Pages must be enabled once in Settings → Pages → Build and deployment → Source: GitHub Actions. The ChatGPT Sites project mentioned earlier is separate and is not modified by this deployment.

**Preferred deployment: GitHub Actions + GitHub Pages.** Push this folder into the root of a GitHub repository on its default `main` branch. In repository **Settings → Pages**, set the build source to **GitHub Actions** once. The workflow then runs on first push and daily thereafter, downloading real data and publishing the resulting site. Repository workflow permissions must allow `contents: write`; Pages must be enabled, and the runner must be able to access the NHL host. Ordinary GitHub Pages is generally a public website; if privacy is important, use private hosting instead.

To run locally (requires internet):

```bash
python -m unittest discover -s tests -v
python -m scripts.update_data --workers 5 --seasons 3
python -m scripts.build_site
python -m http.server -d dist 8000
```

Open http://localhost:8000 after the first successful import. If there is no internet or official feed fails, do **not** substitute a test fixture for live data. The importer persists only actual fetched records.

## Important limits

- This is **historical research**, not predictive win probabilities or sportsbook odds. A hit rate can look unusually high in a small sample, so sample counts are always shown.
- Official NHL site feeds are public but not a guaranteed SLA/API product. Schemas, access rules, and data availability may change. Automated monitoring matters.
- Current team shots allowed is taken from games that provide final SOG in NHL score records. It excludes incomplete games and missing/unavailable SOG. Those games are not zero.
- Daily import may fetch hundreds of players and many historical logs at first boot; do not repeatedly rerun initial imports unnecessarily. The script caches finished historical seasons and score dates and refetches current-season player logs daily.
- GitHub scheduled tasks can be delayed or dropped, and in some repositories may be disabled with inactivity. The website **displays last-sync status** rather than claiming to be live when stale.
- Watchlists currently stay in the same browser/device; no account or cross-device sync exists.
- This package does **not** modify the earlier private Shotboard site. It is prepared for separate deployment or integration into that site's source when editable access is granted.

## Sources

NHL website JSON feeds, including:

- `https://api-web.nhle.com/v1/roster/{team}/current`
- `https://api-web.nhle.com/v1/roster/{team}/{season}`
- `https://api-web.nhle.com/v1/player/{playerId}/game-log/{season}/2`
- `https://api-web.nhle.com/v1/score/{date}`
- `https://api-web.nhle.com/v1/club-schedule-season/{team}/now`

For schemas see [Public NHL API reference](https://github.com/pseudo-r/Public-NHL-API) and NHL community tools. No affiliate or NHL endorsement implied.
