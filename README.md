# OSRS bingo team tracker

Final results of the RNG Rejects bingo
([WOM competition 168538](https://wiseoldman.net/competitions/168538)), which
ran Sun Dec 6 2026 to Mon Dec 7 2026 (UTC). Team Pspspsps (WOM's "Red Team")
won 19 tiles to 13 against Awooo ("Green Team"), with 4 tiles unclaimed.

The page shows the final board, who claimed each tile, how far each team got
on the unclaimed ones, what each player gained on Wise Old Man during the
bingo, and copies a Discord-ready summary.

## How it works

- `site/` is the static page Netlify serves from `main`. It loads three files
  that deploy with it: `snapshot.json` (the scout's final run), `claims.json`
  and `links.json`. Nothing updates on a schedule any more, so a change to any
  of them shows after the next deploy.
- `site/claims.json` lists claimed tiles, entered by hand during the bingo.
  Each entry is a tile id and a team, such as `"zulrah": {"team": "red"}`. XP
  and KC goal tiles count as claimed automatically when a team's WOM total
  reached the target; list one with `"team": "none"` to undo that.
- The winner is `WINNER` in `site/index.html`. Team display names are in
  `TEAM_INFO` there too. The scout matches players by their WOM team names in
  `TEAMS`.
- `scout/bingo_scout.py` works out every player's gains on both teams for the
  last 24 hours and for the whole bingo, maps them to tiles, and writes
  `snapshot.json`. It caches each player's WOM snapshots in a state folder.
  `--verify` also asks WOM for every player's gains and fails on any
  difference. The tile-to-metric mapping is the `TILES` list at the top of the
  file.
- During the bingo, a Netlify scheduled function started
  `.github/workflows/refresh.yml` every 10 minutes, and the workflow committed
  each snapshot to the `data` branch. The function is gone and the workflow
  now runs only when started by hand from the Actions tab. `scripts/refresh.sh`
  does the same from a laptop. The page no longer reads the `data` branch.

## Rebuild the final snapshot

```sh
git archive origin/data state | tar -x -C /some/dir    # the snapshot cache from the data branch
uv run scout/bingo_scout.py --out site/snapshot.json --state /some/dir/state --verify
python3 -m http.server -d site 8000                     # open http://localhost:8000/
```
