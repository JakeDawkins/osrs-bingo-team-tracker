# OSRS bingo team tracker

Scouts which tiles each team is working on in the RNG Rejects bingo
([WOM competition 168538](https://wiseoldman.net/competitions/168538)), using each
player's Wise Old Man gains. The page is one overview of the competition for
both teams (Team Pspspsps is WOM's "Red Team", Awooo is "Green Team"). The
board shows claimed tiles, with switches to add each team's recent activity and
XP guesses. It also flags open tiles both teams are working on and copies a
Discord-ready update.

## How it works

- `scout/bingo_scout.py` works out every player's gains on both teams for the
  last 24 hours and for the whole bingo, maps them to tiles, and writes
  `snapshot.json`. It caches each player's WOM snapshots in `state/players/`
  and computes gains the same way WOM's `/gained` endpoint does, so each run
  only downloads players whose WOM update time moved since the last run (WOM
  sets it to the newest snapshot's time). Every player is re-downloaded in full
  every 6 hours, and when WOM reports imported history, as a safety net.
  `--verify` also asks WOM for every player's gains and fails on any difference.
  The tile-to-metric mapping is the `TILES` list at the top of
  the file, and the teams are the `TEAMS` list.
- `site/claims.json` lists claimed tiles, edited by hand (the page's "Edit
  claims" button opens it on GitHub). Each entry is a tile id and a team, such
  as `"zulrah": {"team": "red", "note": "Tanzanite fang"}`. XP and KC goal
  tiles count as claimed automatically once a team's WOM total reaches the
  target; list one with `"team": "none"` to undo that. The page reads this file
  from GitHub, and `netlify.toml` skips the Netlify deploy when a push changes
  only this file.
- `site/links.json` lists the links under the page title. It works like
  `claims.json`: edit it on GitHub, and the page picks it up without a deploy.
  The page ignores links with a `"team"` field.
- Team display names live in `TEAM_INFO` in `site/index.html`. The scout keeps
  matching players by their WOM team names in `TEAMS`.
- `.github/workflows/refresh.yml` runs the scout every 10 minutes on GitHub Actions and
  commits `snapshot.json` (plus run history in `state/`) to the `data` branch.
  Run it on demand from the Actions tab. `scripts/refresh.sh` does the same
  from a laptop.
- `netlify/functions/trigger-refresh.mjs` is a Netlify scheduled function that
  starts that workflow every 10 minutes through the GitHub API, because GitHub never
  ran the workflow's own cron. It needs the `GITHUB_DISPATCH_TOKEN` env var in
  Netlify (fine-grained token, Actions read/write on this repo).
- `site/` is the static page Netlify serves from `main`. It fetches
  `snapshot.json` from the `data` branch on GitHub every 5 minutes, so data
  updates don't need a Netlify deploy. (Netlify's Free plan charges credits per
  production deploy.)

## Run locally

```sh
uv run scout/bingo_scout.py          # writes site/data/snapshot.json and state/ (first run ~2 min, WOM allows 20 req/min)
uv run scout/bingo_scout.py --verify # same, then checks every player's gains against WOM's own numbers
python3 -m http.server -d site 8000  # open http://localhost:8000/?local
```
