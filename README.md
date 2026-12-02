# OSRS bingo team tracker

Scouts which tiles Green Team is working on in the RNG Rejects bingo
([WOM competition 168538](https://wiseoldman.net/competitions/168538)), using each
Green player's Wise Old Man gains. The page also builds a Discord-ready summary.

## How it works

- `scout/bingo_scout.py` pulls each Green player's gains for the last 24 hours and
  for the whole bingo, maps them to tiles, and writes `snapshot.json`. The
  tile-to-metric mapping is the `TILES` list at the top of the file.
- `.github/workflows/refresh.yml` runs the scout every hour on GitHub Actions and
  commits `snapshot.json` (plus run history in `state/`) to the `data` branch.
  Run it on demand from the Actions tab. `scripts/refresh.sh` does the same
  from a laptop.
- `netlify/functions/trigger-refresh.mjs` is a Netlify scheduled function that
  starts that workflow every hour through the GitHub API, because GitHub never
  ran the workflow's own cron. It needs the `GITHUB_DISPATCH_TOKEN` env var in
  Netlify (fine-grained token, Actions read/write on this repo).
- `site/` is the static page Netlify serves from `main`. It fetches
  `snapshot.json` from the `data` branch on GitHub every 5 minutes, so data
  updates don't need a Netlify deploy. (Netlify's Free plan charges credits per
  production deploy.)

## Run locally

```sh
uv run scout/bingo_scout.py          # writes site/data/snapshot.json and state/ (takes ~2 min, WOM allows 20 req/min)
python3 -m http.server -d site 8000  # open http://localhost:8000/?local
```
