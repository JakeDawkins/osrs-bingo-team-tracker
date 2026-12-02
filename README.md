# OSRS bingo team tracker

Scouts which tiles each team is working on in the RNG Rejects bingo
([WOM competition 168538](https://wiseoldman.net/competitions/168538)), using each
player's Wise Old Man gains. The page toggles between Red Team (us) and Green
Team, shows which tiles each team has claimed, flags open tiles both teams are
working on, and copies a Discord-ready update for the team in view.

## How it works

- `scout/bingo_scout.py` pulls every player's gains on both teams for the last
  24 hours and for the whole bingo, maps them to tiles, and writes
  `snapshot.json`. The tile-to-metric mapping is the `TILES` list at the top of
  the file, and the teams are the `TEAMS` list.
- `site/claims.json` lists claimed tiles, edited by hand (the page's "Edit
  claims" button opens it on GitHub). Each entry is a tile id and a team, such
  as `"zulrah": {"team": "red", "note": "Tanzanite fang"}`. XP and KC goal
  tiles count as claimed automatically once a team's WOM total reaches the
  target; list one with `"team": "none"` to undo that. The page reads this file
  from GitHub, and `netlify.toml` skips the Netlify deploy when a push changes
  only this file.
- `site/links.json` lists the docs linked under the page title (rules, plans
  and so on). It works like `claims.json`: edit it on GitHub, and the page picks
  it up without a deploy. A link with `"team": "red"` shows only in the Red
  view, but it is still public in the file and the page source.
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
