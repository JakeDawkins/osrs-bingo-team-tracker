# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Bingo scout for both teams.

Pulls every team's gains from Wise Old Man (WOM), maps them to bingo tiles,
and writes a snapshot JSON that site/index.html renders. Which tiles are
claimed lives in site/claims.json, which the page reads directly.

Run: uv run scout/bingo_scout.py [--out PATH] [--state DIR]
(defaults: site/data/snapshot.json and state/)
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

COMPETITION_ID = 168538
# Teams as named on WOM. "key" is the short id the page and claims.json use.
TEAMS = [
    dict(name="Red Team", key="red", ours=True),
    dict(name="Green Team", key="green", ours=False),
]
API = "https://api.wiseoldman.net/v2"
USER_AGENT = "bingo-scout"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "site" / "data" / "snapshot.json"
DEFAULT_STATE = ROOT / "state"

# Minimum gain in a window before it counts as evidence.
SKILL_MIN_XP = 15_000
COMBAT_MIN_XP = 40_000  # summed combat XP with almost no tracked boss KC
STALE_HOURS = 24  # a player not updated on WOM in this long has unknown recent activity

# Evidence strength -> weight in the tile score.
WEIGHT = {"tracked": 1.0, "strong": 1.0, "partial": 0.5, "guess": 0.35}

COMBAT_SKILLS = ["attack", "strength", "defence", "ranged", "magic", "hitpoints"]

# Board, row by row, as on the bingo image. Each tile lists the WOM metrics that
# hint someone is working on it. "tracked" = the tile itself is a WOM total.
# "strong" = KC that only makes sense for this tile. "partial" = KC that also
# feeds other tiles. "guess" = XP that could mean several tiles.
# Edit freely: metric names must match WOM's (see api.wiseoldman.net docs).
TILES = [
    # row 1
    dict(id="agility", name="1.5m Agility EXP", target=1_500_000, unit="xp",
         signals=[("agility", "tracked")]),
    dict(id="wintertodt", name="200 Wintertodt KC", target=200, unit="kc",
         signals=[("wintertodt", "tracked")]),
    dict(id="revenant", name="Revenant Unique",
         signals=[("slayer", "guess"), ("@combat", "guess")],
         note="Revenant kills are not on the hiscores. Only combat or slayer XP with no boss KC hints at it."),
    dict(id="huey", name="3 Huey Uniques", signals=[("the_hueycoatl", "strong")]),
    dict(id="zenyte", name="2 Zenyte Shards",
         signals=[("slayer", "guess"), ("@combat", "guess")],
         note="Demonic gorillas are not on the hiscores. Combat or slayer XP with no boss KC hints at it."),
    dict(id="dt2", name="Any DT2 SRA/Ring",
         signals=[("duke_sucellus", "strong"), ("the_leviathan", "strong"),
                  ("the_whisperer", "strong"), ("vardorvis", "strong"),
                  ("dagannoth_prime", "partial"), ("dagannoth_rex", "partial"),
                  ("dagannoth_supreme", "partial")]),
    # row 2
    dict(id="titans", name="200 Royal Titans KC", target=200, unit="kc",
         signals=[("the_royal_titans", "tracked")]),
    dict(id="barrows", name="4 Barrows Uniques", signals=[("barrows_chests", "strong")]),
    dict(id="zalcano", name="Zalcano Unique", signals=[("zalcano", "strong")]),
    dict(id="muspah", name="50 Muspah KC", target=50, unit="kc",
         signals=[("phantom_muspah", "tracked")]),
    dict(id="jar", name="Any Jar",
         signals=[(m, "partial") for m in [
             "kraken", "cerberus", "abyssal_sire", "grotesque_guardians",
             "alchemical_hydra", "kalphite_queen", "thermonuclear_smoke_devil",
             "zulrah", "skotizo", "sarachnis", "vorkath", "corporeal_beast",
             "araxxor", "nightmare", "phosanis_nightmare"]]),
    dict(id="thieving", name="2m Thieving EXP", target=2_000_000, unit="xp",
         signals=[("thieving", "tracked")]),
    # row 3
    dict(id="amox", name="200 Amoxliatl KC", target=200, unit="kc",
         signals=[("amoxliatl", "tracked")]),
    dict(id="gotr", name="100 GotR KC", target=100, unit="kc",
         signals=[("guardians_of_the_rift", "tracked")]),
    dict(id="construction", name="2m Construction EXP", target=2_000_000, unit="xp",
         signals=[("construction", "tracked")]),
    dict(id="champion", name="Any Champion Scroll", signals=[],
         note="Champion scroll monsters are not on the hiscores. WOM cannot see this tile."),
    dict(id="forestry", name="2 Forestry Uniques", signals=[("woodcutting", "guess")]),
    dict(id="cox", name="Any COX Purple",
         signals=[("chambers_of_xeric", "strong"), ("chambers_of_xeric_challenge_mode", "strong")]),
    # row 4
    dict(id="enhcrystal", name="Enh Tele Crystal", signals=[("thieving", "guess")],
         note="Elf pickpocketing shows up as thieving XP, which also feeds the 2m Thieving tile."),
    dict(id="mole", name="200 Giant Mole KC", target=200, unit="kc",
         signals=[("giant_mole", "tracked")]),
    dict(id="slayerhelm", name="Slayer Helm Head",
         signals=[(m, "partial") for m in [
             "king_black_dragon", "kalphite_queen", "abyssal_sire", "skotizo",
             "vorkath", "alchemical_hydra", "araxxor"]]),
    dict(id="gwd", name="Any GWD Hilt",
         signals=[(m, "strong") for m in [
             "general_graardor", "kreearra", "commander_zilyana", "kril_tsutsaroth", "nex"]]),
    dict(id="farming", name="2m Farming EXP", target=2_000_000, unit="xp",
         signals=[("farming", "tracked")]),
    dict(id="moons", name="4 Moons Uniques", signals=[("lunar_chests", "strong")]),
    # row 5
    dict(id="tds", name="2 TDs Uniques",
         signals=[("slayer", "guess"), ("@combat", "guess")],
         note="Tormented demons are not on the hiscores. Slayer or combat XP with no boss KC hints at it."),
    dict(id="smithing", name="1.5m Smithing EXP", target=1_500_000, unit="xp",
         signals=[("smithing", "tracked")]),
    dict(id="gauntlet", name="2 Gauntlet Uniques",
         signals=[("the_gauntlet", "strong"), ("the_corrupted_gauntlet", "strong")]),
    dict(id="inky", name="Inky Paint", signals=[("sailing", "guess")],
         note="Sailing krakens are not on the hiscores. Sailing XP hints at it."),
    dict(id="zulrah", name="2 Zulrah Uniques", signals=[("zulrah", "strong")]),
    dict(id="ward", name="All 3 Pieces Either Ward",
         signals=[("chaos_fanatic", "strong"), ("crazy_archaeologist", "strong"), ("scorpia", "strong")]),
    # row 6
    dict(id="voidwaker", name="Voidwaker Piece",
         signals=[(m, "strong") for m in [
             "callisto", "artio", "venenatis", "spindel", "vetion", "calvarion"]]),
    dict(id="toa", name="Any TOA Purple",
         signals=[("tombs_of_amascut", "strong"), ("tombs_of_amascut_expert", "strong")]),
    dict(id="scurrius", name="200 Scurrius KC", target=200, unit="kc",
         signals=[("scurrius", "tracked")]),
    dict(id="crafting", name="2m Crafting EXP", target=2_000_000, unit="xp",
         signals=[("crafting", "tracked")]),
    dict(id="bloodshard", name="Blood Shard",
         signals=[("thieving", "guess"), ("@combat", "guess")],
         note="Vyre pickpocketing shows up as thieving XP. Venator kills only show as combat XP."),
    dict(id="tempoross", name="200 Tempoross KC", target=200, unit="kc",
         signals=[("tempoross", "tracked")]),
]

PRETTY = {
    "@combat": "combat XP (no boss KC)",
    "the_hueycoatl": "Hueycoatl", "the_royal_titans": "Royal Titans",
    "barrows_chests": "Barrows chests", "phantom_muspah": "Phantom Muspah",
    "guardians_of_the_rift": "GotR", "chambers_of_xeric": "CoX",
    "chambers_of_xeric_challenge_mode": "CoX CM", "lunar_chests": "Moons chests",
    "the_gauntlet": "Gauntlet", "the_corrupted_gauntlet": "Corrupted Gauntlet",
    "tombs_of_amascut": "ToA", "tombs_of_amascut_expert": "ToA expert",
    "kreearra": "Kree'arra", "kril_tsutsaroth": "K'ril", "vetion": "Vet'ion",
    "thermonuclear_smoke_devil": "Thermy", "phosanis_nightmare": "Phosani's",
    "king_black_dragon": "KBD", "kalphite_queen": "KQ",
}


def pretty(metric: str) -> str:
    return PRETTY.get(metric, metric.replace("_", " ").title())


# ---------------------------------------------------------------- WOM client

_last_call = 0.0


def wom_get(path: str, params: dict | None = None) -> dict | list:
    """GET from WOM, staying under the 20 requests/minute anonymous limit."""
    global _last_call
    url = f"{API}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        wait = 3.2 - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                reset = int(e.headers.get("ratelimit-reset", "60") or 60)
                time.sleep(min(max(reset, 5), 65))
                continue
            if e.code >= 500 and attempt < 4:
                time.sleep(5)
                continue
            raise
        except urllib.error.URLError:
            if attempt < 4:
                time.sleep(5)
                continue
            raise
    raise RuntimeError(f"WOM kept rate limiting {url}")


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def flatten_gains(payload: dict) -> dict[str, float]:
    """WOM /gained payload -> {metric: gained} (xp for skills, kc/score otherwise)."""
    out: dict[str, float] = {}
    data = payload.get("data", {})
    for name, row in data.get("skills", {}).items():
        out[name] = row["experience"]["gained"]
    for name, row in data.get("bosses", {}).items():
        out[name] = row["kills"]["gained"]
    for name, row in data.get("activities", {}).items():
        out[name] = row["score"]["gained"]
    return out


# ---------------------------------------------------------------- analysis

def evidence_for(gains: dict[str, float]) -> list[tuple[str, str, float]]:
    """Return (tile_id, metric, gained) with strength looked up later."""
    boss_kc = sum(v for k, v in gains.items() if k in BOSS_METRICS and v > 0)
    combat = sum(max(gains.get(s, 0), 0) for s in COMBAT_SKILLS)
    hits = []
    for tile in TILES:
        for metric, strength in tile["signals"]:
            if metric == "@combat":
                if combat >= COMBAT_MIN_XP and boss_kc < 3:
                    hits.append((tile["id"], metric, strength, combat))
                continue
            g = gains.get(metric, 0) or 0
            if g <= 0:
                continue
            if metric in SKILL_METRICS and g < SKILL_MIN_XP:
                continue
            hits.append((tile["id"], metric, strength, g))
    return hits


SKILL_METRICS: set[str] = set()
BOSS_METRICS: set[str] = set()


def fmt_num(v: float, unit: str | None = None) -> str:
    v = float(v)
    if abs(v) >= 1_000_000:
        s = f"{v / 1_000_000:.2f}".rstrip("0").rstrip(".") + "m"
    elif abs(v) >= 10_000:
        s = f"{v / 1000:.0f}k"
    elif abs(v) >= 1000:
        s = f"{v / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    else:
        s = f"{int(v)}"
    if unit == "kc":
        return f"{s} kc"
    if unit == "xp":
        return f"{s} xp"
    return s


def evidence_text(metric: str, gained: float) -> str:
    unit = "xp" if metric in SKILL_METRICS or metric == "@combat" else "kc"
    label = pretty(metric) if metric != "@combat" else "combat"
    if metric == "@combat":
        return f"{fmt_num(gained, 'xp')} combat, no boss KC"
    if unit == "xp":
        return f"{fmt_num(gained, 'xp')} {label.lower()}"
    if metric == "guardians_of_the_rift":
        return f"{int(gained)} GotR games"
    return f"{int(gained)} {label}"




# ---------------------------------------------------------------- snapshot cache
#
# WOM's /gained endpoint compares two snapshots: the first one at or after the
# window start, and the latest one at or before the window end
# (FindPlayerDeltasService.ts in the wise-old-man repo). Instead of asking for
# gains for every player on every run, we keep each player's recent snapshots
# on the data branch and do the same comparison here. A player is only fetched
# again when WOM has a snapshot we have not seen: WOM sets player.updatedAt to
# the newest snapshot's createdAt (UpdatePlayerService.ts), and the competition
# endpoint returns updatedAt for every participant in one request.

FULL_SYNC_HOURS = 6  # re-download every player this often, in case WOM edits history


def snapshot_values(snap: dict) -> dict[str, float]:
    """WOM snapshot -> {metric: value}. Values of 0 or -1 are dropped; WOM treats both as -1."""
    out: dict[str, float] = {}
    data = snap.get("data", {})
    for group, key in (("skills", "experience"), ("bosses", "kills"), ("activities", "score")):
        for name, row in data.get(group, {}).items():
            v = row.get(key)
            if v and v > 0:
                out[name] = v
    return out


def gains_between(snaps: list[dict], start: str, end: str) -> dict[str, float]:
    """Same result as WOM's /players/:name/gained?startDate=start&endDate=end.

    snaps: [{"t": createdAt, "v": {metric: value}}] sorted oldest first.
    Mirrors calculateValueDiff in WOM's delta.utils.ts.
    """
    s_dt, e_dt = parse_iso(start), parse_iso(end)
    first = next((x for x in snaps if parse_iso(x["t"]) >= s_dt), None)
    last = next((x for x in reversed(snaps) if parse_iso(x["t"]) <= e_dt), None)
    out = {m: 0 for m in ALL_METRICS}
    if not first or not last:
        return out  # no snapshot in the window: WOM returns all zeros
    for m in ALL_METRICS:
        sv = first["v"].get(m, -1)
        ev = last["v"].get(m, -1)
        g = max(0, ev - max(sv, 0))
        if m == "overall" and sv == -1:
            g = 0
        out[m] = g
    return out


ALL_METRICS: list[str] = []


class SnapshotCache:
    """Per-player snapshot files in <state>/players/<playerId>.json."""

    def __init__(self, state_dir: Path, full_sync: bool = False):
        self.dir = state_dir / "players"
        self.meta_path = state_dir / "metrics.json"
        self.force_full = full_sync
        self.fetched_full = 0
        self.fetched_new = 0
        self.requests = 0
        self.seen: set[str] = set()
        if self.meta_path.exists():
            meta = json.loads(self.meta_path.read_text())
            self._set_metrics(meta)
        else:
            self.force_full = True  # first run, or the metric list was lost

    def _set_metrics(self, meta: dict) -> None:
        SKILL_METRICS.clear(); SKILL_METRICS.update(meta["skills"])
        BOSS_METRICS.clear(); BOSS_METRICS.update(meta["bosses"])
        ALL_METRICS[:] = meta["skills"] + meta["bosses"] + meta["activities"]

    def _path(self, pl: dict) -> Path:
        return self.dir / f"{pl['id']}.json"

    def _load(self, pl: dict) -> dict | None:
        path = self._path(pl)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            return None

    def cached_snapshots(self, pl: dict) -> list[dict] | None:
        c = self._load(pl)
        return c["snapshots"] if c else None

    def _fetch(self, username: str, start: str, end: str) -> list[dict]:
        """All snapshots with start <= createdAt <= end, oldest first."""
        out, offset, limit = [], 0, 200
        while True:
            page = wom_get(f"/players/{urllib.parse.quote(username)}/snapshots",
                           {"startDate": start, "endDate": end, "limit": limit, "offset": offset})
            self.requests += 1
            if page and not ALL_METRICS:
                d = page[0]["data"]
                meta = {"skills": list(d["skills"]), "bosses": list(d["bosses"]),
                        "activities": list(d["activities"])}
                self._set_metrics(meta)
                self.meta_path.parent.mkdir(parents=True, exist_ok=True)
                self.meta_path.write_text(json.dumps(meta))
            out += [{"t": x["createdAt"], "v": snapshot_values(x)} for x in page]
            if len(page) < limit:
                break
            offset += limit
        return sorted(out, key=lambda x: parse_iso(x["t"]))

    def snapshots_for(self, pl: dict, now: datetime, recent: dict, longer: dict) -> list[dict]:
        """Bring one player's cache up to date and return its snapshots."""
        self.seen.add(str(pl["id"]))
        cache = self._load(pl)
        updated = parse_iso(pl.get("updatedAt"))
        need_from = min(parse_iso(recent["start"]), parse_iso(longer["start"]))
        fetch_end = iso(now + timedelta(minutes=5))  # a snapshot made mid-run is fine to include
        latest = parse_iso(cache["snapshots"][-1]["t"]) if cache and cache["snapshots"] else None
        # Newest updatedAt we have already synced to. Players with no snapshot in
        # the window have no "latest", so this is what stops refetching them.
        seen = parse_iso(cache.get("seenUpdatedAt")) if cache else None

        full = (self.force_full or cache is None
                or cache.get("lastImportedAt") != pl.get("lastImportedAt")  # WOM back-filled history
                or parse_iso(cache.get("syncedAt")) is None
                or now - parse_iso(cache["syncedAt"]) >= timedelta(hours=FULL_SYNC_HOURS)
                or parse_iso(cache.get("from")) is None
                or parse_iso(cache["from"]) > need_from  # cache does not reach back far enough
                # WOM deleted snapshots. The slack covers a snapshot made mid-run that a
                # briefly cached competition response does not show yet.
                or (latest and updated and latest > updated + timedelta(minutes=30)))
        if full:
            snaps = self._fetch(pl["username"], iso(need_from), fetch_end)
            cache = {"syncedAt": iso(now), "from": iso(need_from)}
            self.fetched_full += 1
        elif updated and (seen is None or updated > seen):
            # Inclusive of our newest snapshot so a shared timestamp is never skipped.
            since = cache["snapshots"][-1]["t"] if cache["snapshots"] else cache["from"]
            new = self._fetch(pl["username"], since, fetch_end)
            have = {x["t"] for x in cache["snapshots"]}
            snaps = sorted(cache["snapshots"] + [x for x in new if x["t"] not in have],
                           key=lambda x: parse_iso(x["t"]))
            self.fetched_new += 1
        else:
            return cache["snapshots"]

        snaps = self._prune(snaps, recent, longer)
        cache.update(username=pl["username"], lastImportedAt=pl.get("lastImportedAt"),
                     seenUpdatedAt=pl.get("updatedAt"), snapshots=snaps)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._path(pl).write_text(json.dumps(cache, separators=(",", ":")))
        return snaps

    @staticmethod
    def _prune(snaps: list[dict], recent: dict, longer: dict) -> list[dict]:
        """Keep only snapshots a current or later window can still use.

        Window starts only move forward, so anything older than the earliest
        start is never needed again, except the first snapshot of a fixed
        window (the bingo itself) and the newest snapshot.
        """
        r_start, l_start = parse_iso(recent["start"]), parse_iso(longer["start"])
        keep_from = min(r_start, l_start) if longer.get("sliding") else r_start
        first_long = next((x for x in snaps if parse_iso(x["t"]) >= l_start), None)
        return [x for i, x in enumerate(snaps)
                if parse_iso(x["t"]) >= keep_from or x is first_long or i == len(snaps) - 1]

    def drop_unseen(self) -> None:
        """Remove files for players who left the competition."""
        if self.dir.exists():
            for f in self.dir.glob("*.json"):
                if f.stem not in self.seen:
                    f.unlink()


def scout_team(members: list[dict], now: datetime, recent: dict, longer: dict,
               cache: "SnapshotCache") -> dict:
    """Pull gains for one team and score every tile from them."""
    players_out, errors = [], []
    per_player_hits: dict[str, dict[str, list]] = {}
    for p in members:
        pl = p["player"]
        name = pl["displayName"]
        try:
            snaps = cache.snapshots_for(pl, now, recent, longer)
        except Exception as e:  # keep going; one bad player should not sink the run
            errors.append(f"{name}: {e}")
            snaps = cache.cached_snapshots(pl)
            if snaps is None:
                continue  # nothing cached either, so leave this player out
        rg = gains_between(snaps, recent["start"], recent["end"])
        lg = gains_between(snaps, longer["start"], longer["end"])
        updated = parse_iso(pl.get("updatedAt"))
        stale = updated is None or (now - updated) > timedelta(hours=STALE_HOURS)
        per_player_hits[name] = {"recent": evidence_for(rg), "longer": evidence_for(lg)}

        def top(g):
            rows = [(k, v) for k, v in g.items() if v > 0 and k != "overall"
                    and (k in SKILL_METRICS or k in BOSS_METRICS or k == "guardians_of_the_rift")]
            skills = sorted([r for r in rows if r[0] in SKILL_METRICS], key=lambda r: -r[1])[:3]
            kcs = sorted([r for r in rows if r[0] not in SKILL_METRICS], key=lambda r: -r[1])[:4]
            return [evidence_text(k, v) for k, v in kcs + skills]

        players_out.append({
            "name": name,
            "updatedAt": pl.get("updatedAt"),
            "lastChangedAt": pl.get("lastChangedAt"),
            "stale": stale,
            "recentXp": rg.get("overall", 0),
            "longerXp": lg.get("overall", 0),
            "recentTop": top(rg),
            "longerTop": top(lg),
            "clogRecent": rg.get("collections_logged", 0),
            "clogLonger": lg.get("collections_logged", 0),
        })

    tiles = {}
    for tile in TILES:
        ev = []
        now_players, long_players = set(), set()
        score_now = score_long = 0.0
        strengths_now = set()
        for player, hits in per_player_hits.items():
            best_now = best_long = 0.0
            for tid, metric, strength, g in hits["recent"]:
                if tid != tile["id"]:
                    continue
                ev.append({"player": player, "window": "24h", "strength": strength,
                           "text": evidence_text(metric, g)})
                now_players.add(player)
                strengths_now.add(strength)
                best_now = max(best_now, WEIGHT[strength])
            for tid, metric, strength, g in hits["longer"]:
                if tid != tile["id"]:
                    continue
                # Every player gets whole-bingo evidence, so the final results page can
                # show bingo totals even for players who also had gains in the last 24h.
                ev.append({"player": player, "window": "longer", "strength": strength,
                           "text": evidence_text(metric, g)})
                long_players.add(player)
                best_long = max(best_long, WEIGHT[strength])
            score_now += best_now
            score_long += best_long
        guess_only = bool(strengths_now) and strengths_now <= {"guess"}
        # Activity only. Claims and progress toward a total are applied by the page.
        if score_now >= 2.5 and not guess_only:
            activity = "hot"
        elif score_now >= 0.9 and not guess_only:
            activity = "active"
        elif score_now > 0:
            activity = "possible"
        elif score_long > 0:
            activity = "earlier"
        else:
            activity = "quiet"
        tiles[tile["id"]] = {
            "peopleNow": len(now_players), "peopleLonger": len(long_players),
            "score": round(score_now + 0.3 * score_long, 2),
            "guessOnly": guess_only, "activity": activity,
            "evidence": sorted(ev, key=lambda e: (e["window"] != "24h",
                                                  -WEIGHT[e["strength"]], e["player"].lower())),
        }
    return {"players": sorted(players_out, key=lambda p: -p["recentXp"]),
            "tiles": tiles, "errors": errors}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE,
                    help="where run history and the snapshot cache are kept")
    ap.add_argument("--full-sync", action="store_true",
                    help="re-download every player's snapshots instead of only new ones")
    ap.add_argument("--verify", action="store_true",
                    help="also ask WOM for each player's gains and fail if ours differ")
    args = ap.parse_args()
    out_path, state_dir = args.out.resolve(), args.state.resolve()
    now = datetime.now(timezone.utc)
    comp = wom_get(f"/competitions/{COMPETITION_ID}")
    starts = parse_iso(comp["startsAt"])
    ends = parse_iso(comp["endsAt"])
    started = now >= starts
    finished = now >= ends

    recent_end = min(now, ends)
    recent = {"label": "Last 24 hours", "start": iso(recent_end - timedelta(hours=24)), "end": iso(recent_end)}
    if started:
        longer = {"label": "Since bingo start", "start": iso(starts), "end": iso(recent_end)}
    else:
        longer = {"label": "Last 7 days (before bingo start)", "sliding": True,
                  "start": iso(now - timedelta(days=7)), "end": iso(now)}
    state_dir.mkdir(parents=True, exist_ok=True)
    cache = SnapshotCache(state_dir, full_sync=args.full_sync)

    parts = comp["participations"]
    teams_out, team_data, totals = [], {}, {}
    for team in TEAMS:
        members = [p for p in parts if p.get("teamName") == team["name"]]
        # Team totals for XP/KC goal tiles straight from the competition deltas.
        tot: dict[str, float] = {}
        for p in members:
            for d in p.get("deltas", []):
                tot[d["metric"]] = tot.get(d["metric"], 0) + max(d["values"]["gained"], 0)
        totals[team["key"]] = tot
        team_data[team["key"]] = scout_team(members, now, recent, longer, cache)
        teams_out.append({**team, "size": len(members)})
    cache.drop_unseen()
    mismatches = verify_against_wom(parts, cache, recent, longer) if args.verify else []

    tiles_out = []
    for idx, tile in enumerate(TILES):
        row = {
            "id": tile["id"], "name": tile["name"], "row": idx // 6, "col": idx % 6,
            "note": tile.get("note"), "trackable": bool(tile["signals"]),
            "teams": {k: d["tiles"][tile["id"]] for k, d in team_data.items()},
        }
        if "target" in tile:
            metric = tile["signals"][0][0]
            row.update(target=tile["target"], unit=tile["unit"], metric=metric,
                       totals={k: totals[k].get(metric, 0) for k in team_data})
        tiles_out.append(row)

    snapshot = {
        "version": 2,
        "generatedAt": iso(now),
        "competition": {
            "id": COMPETITION_ID, "title": comp["title"], "startsAt": comp["startsAt"],
            "endsAt": comp["endsAt"], "started": started, "finished": finished,
            "url": f"https://wiseoldman.net/competitions/{COMPETITION_ID}",
        },
        "teams": teams_out,
        "windows": {"recent": recent, "longer": longer},
        "players": {k: d["players"] for k, d in team_data.items()},
        "errors": {k: d["errors"] for k, d in team_data.items()},
        "tiles": tiles_out,
    }

    fetch_stats = {"full": cache.fetched_full, "new": cache.fetched_new, "requests": 1 + cache.requests}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, indent=1))
    (state_dir / "last_tiles.json").unlink(missing_ok=True)  # no longer used
    with (state_dir / "history.jsonl").open("a") as f:
        f.write(json.dumps({"at": snapshot["generatedAt"], "v": 2, "fetch": fetch_stats, "tiles": {
            t["id"]: {k: [t["teams"][k]["peopleNow"], (t.get("totals") or {}).get(k)] for k in team_data}
            for t in tiles_out}}) + "\n")
    n_players = sum(len(d["players"]) for d in team_data.values())
    n_errors = sum(len(d["errors"]) for d in team_data.values())
    print(f"wrote {out_path}: {n_players} players, {n_errors} errors; "
          f"WOM requests {fetch_stats['requests']} ({cache.fetched_full} full syncs, "
          f"{cache.fetched_new} players with new snapshots)")
    if args.verify:
        for m in mismatches:
            print("MISMATCH", m)
        print(f"verify: {len(mismatches)} mismatches")
        return 1 if mismatches else 0
    return 0


def verify_against_wom(parts: list[dict], cache: SnapshotCache, recent: dict, longer: dict) -> list[str]:
    """Compare locally computed gains with WOM's /gained for every player and both windows."""
    out = []
    for p in parts:
        pl = p["player"]
        snaps = cache.cached_snapshots(pl) or []
        for label, w in (("24h", recent), ("longer", longer)):
            theirs = flatten_gains(wom_get(f"/players/{urllib.parse.quote(pl['username'])}/gained",
                                           {"startDate": w["start"], "endDate": w["end"]}))
            ours = gains_between(snaps, w["start"], w["end"])
            for m in sorted(set(theirs) | set(ours)):
                if round(theirs.get(m, 0), 3) != round(ours.get(m, 0), 3):
                    out.append(f"{pl['displayName']} {label} {m}: WOM {theirs.get(m)} vs ours {ours.get(m)}")
    return out


if __name__ == "__main__":
    sys.exit(main())
