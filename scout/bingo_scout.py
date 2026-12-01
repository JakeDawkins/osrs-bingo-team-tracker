# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Green team bingo scout.

Pulls Green Team's gains from Wise Old Man (WOM), maps them to bingo tiles,
and writes a snapshot JSON that site/index.html renders.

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
WATCH_TEAM = "Green Team"
OUR_TEAM = "Red Team"
# The page swaps this placeholder for its own URL, so the link follows wherever it is hosted.
SITE_URL_PLACEHOLDER = "{{SITE_URL}}"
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


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE,
                    help="where the previous run and history are kept")
    args = ap.parse_args()
    out_path, state_dir = args.out.resolve(), args.state.resolve()
    now = datetime.now(timezone.utc)
    comp = wom_get(f"/competitions/{COMPETITION_ID}")
    starts = parse_iso(comp["startsAt"])
    ends = parse_iso(comp["endsAt"])
    started = now >= starts
    finished = now >= ends

    parts = comp["participations"]
    green = [p for p in parts if p.get("teamName") == WATCH_TEAM]
    red = [p for p in parts if p.get("teamName") == OUR_TEAM]

    # Team totals for WOM-tracked tiles straight from the competition deltas.
    def team_totals(team):
        tot: dict[str, float] = {}
        for p in team:
            for d in p.get("deltas", []):
                tot[d["metric"]] = tot.get(d["metric"], 0) + max(d["values"]["gained"], 0)
        return tot

    green_tot, red_tot = team_totals(green), team_totals(red)

    recent_end = min(now, ends)
    recent_start = recent_end - timedelta(hours=24)
    if started:
        comp_window = {"label": "Since bingo start", "start": iso(starts), "end": iso(recent_end)}
    else:
        comp_window = {"label": "Last 7 days (before bingo start)",
                       "start": iso(now - timedelta(days=7)), "end": iso(now)}

    players_out = []
    per_player_hits: dict[str, dict[str, list]] = {}
    errors = []
    for p in green:
        pl = p["player"]
        name = pl["displayName"]
        uname = urllib.parse.quote(pl["username"])
        try:
            recent = wom_get(f"/players/{uname}/gained",
                             {"startDate": iso(recent_start), "endDate": iso(recent_end)})
            longer = wom_get(f"/players/{uname}/gained",
                             {"startDate": comp_window["start"], "endDate": comp_window["end"]})
        except Exception as e:  # keep going; one bad player should not sink the run
            errors.append(f"{name}: {e}")
            continue
        if not SKILL_METRICS:
            SKILL_METRICS.update(recent["data"]["skills"].keys())
            BOSS_METRICS.update(recent["data"]["bosses"].keys())
        rg, lg = flatten_gains(recent), flatten_gains(longer)
        updated = parse_iso(pl.get("updatedAt"))
        changed = parse_iso(pl.get("lastChangedAt"))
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

    # Previous snapshot for "change since last run".
    prev = {}
    prev_path = state_dir / "last_tiles.json"
    if prev_path.exists():
        try:
            prev = json.loads(prev_path.read_text())
        except json.JSONDecodeError:
            prev = {}

    tiles_out = []
    for idx, tile in enumerate(TILES):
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
                if player not in now_players:
                    ev.append({"player": player, "window": "longer", "strength": strength,
                               "text": evidence_text(metric, g)})
                long_players.add(player)
                best_long = max(best_long, WEIGHT[strength])
            score_now += best_now
            score_long += best_long

        row = {
            "id": tile["id"], "name": tile["name"], "row": idx // 6, "col": idx % 6,
            "peopleNow": len(now_players), "peopleLonger": len(long_players),
            "score": round(score_now + 0.3 * score_long, 2),
            "guessOnly": bool(strengths_now) and strengths_now <= {"guess"},
            "evidence": sorted(ev, key=lambda e: (e["window"] != "24h",
                                                  -WEIGHT[e["strength"]], e["player"].lower())),
            "note": tile.get("note"),
            "trackable": bool(tile["signals"]),
            "prevPeopleNow": prev.get(tile["id"], {}).get("peopleNow"),
        }
        if "target" in tile:
            metric = tile["signals"][0][0]
            g, r = green_tot.get(metric, 0), red_tot.get(metric, 0)
            row.update(target=tile["target"], unit=tile["unit"], metric=metric,
                       green=g, red=r, greenPct=round(100 * g / tile["target"], 1),
                       redPct=round(100 * r / tile["target"], 1))
        # Status
        if "target" in tile and row["green"] >= tile["target"]:
            status = "claimed"
        elif "target" in tile and row["greenPct"] >= 75:
            status = "close"
        elif score_now >= 2.5 and not row["guessOnly"]:
            status = "hot"
        elif score_now >= 0.9 and not row["guessOnly"]:
            status = "active"
        elif score_now > 0:
            status = "possible"
        elif score_long > 0:
            status = "earlier"
        else:
            status = "quiet"
        row["status"] = status
        tiles_out.append(row)

    snapshot = {
        "generatedAt": iso(now),
        "competition": {
            "id": COMPETITION_ID, "title": comp["title"], "startsAt": comp["startsAt"],
            "endsAt": comp["endsAt"], "started": started, "finished": finished,
            "url": f"https://wiseoldman.net/competitions/{COMPETITION_ID}",
        },
        "watchTeam": WATCH_TEAM, "ourTeam": OUR_TEAM,
        "windows": {"recent": {"label": "Last 24 hours", "start": iso(recent_start), "end": iso(recent_end)},
                    "longer": comp_window},
        "players": sorted(players_out, key=lambda p: -p["recentXp"]),
        "tiles": tiles_out,
        "errors": errors,
    }
    snapshot["discord"] = discord_message(snapshot)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, indent=1))
    prev_path.write_text(json.dumps({t["id"]: {"peopleNow": t["peopleNow"]} for t in tiles_out}))
    hist = state_dir / "history.jsonl"
    with hist.open("a") as f:
        f.write(json.dumps({"at": snapshot["generatedAt"],
                            "tiles": {t["id"]: [t["peopleNow"], t.get("green")] for t in tiles_out}}) + "\n")
    print(f"wrote {out_path}: {len(players_out)} players, {len(errors)} errors")
    return 0


def discord_message(s: dict) -> str:
    ts = int(parse_iso(s["generatedAt"]).timestamp())
    tiles = s["tiles"]
    lines = [f"**{s['watchTeam']} scout** (updated <t:{ts}:R>)"]
    if not s["competition"]["started"]:
        start_ts = int(parse_iso(s["competition"]["startsAt"]).timestamp())
        lines.append(f"_Bingo starts <t:{start_ts}:F>. This is pre-bingo activity._")

    def who(t, n=3):
        now_ev = [e for e in t["evidence"] if e["window"] == "24h"]
        seen, bits = set(), []
        for e in now_ev:
            if e["player"] in seen:
                continue
            seen.add(e["player"])
            bits.append(f"{e['player']} {e['text']}")
        extra = len(seen) - n
        out = ", ".join(bits[:n])
        return out + (f", +{extra} more" if extra > 0 else "")

    claimed = [t for t in tiles if t["status"] == "claimed"]
    close = sorted([t for t in tiles if t["status"] == "close"], key=lambda t: -t["greenPct"])
    if claimed:
        lines.append("**Green has hit the total (check if claimed):** " + ", ".join(
            f"{t['name']} ({fmt_num(t['green'])}/{fmt_num(t['target'])})" for t in claimed))
    if close:
        lines.append("**Green is close:** " + ", ".join(
            f"{t['name']} {t['greenPct']:.0f}% (red {t['redPct']:.0f}%)" for t in close))

    hot = sorted([t for t in tiles if t["status"] in ("hot", "active", "close")
                  and t["peopleNow"] > 0], key=lambda t: (-t["score"], -t["peopleNow"]))[:6]
    if hot:
        lines.append("**Working on now (last 24h):**")
        for t in hot:
            prog = ""
            if "target" in t and s["competition"]["started"]:
                prog = f" [{t['greenPct']:.0f}% done]"
            lines.append(f"- {t['name']}: {t['peopleNow']} player{'s' if t['peopleNow'] != 1 else ''}{prog} ({who(t)})")
    guesses = sorted([t for t in tiles if t["status"] == "possible"], key=lambda t: -t["score"])[:4]
    if guesses:
        lines.append("**Maybe (guesses from XP):** " + ", ".join(
            f"{t['name']} ({t['peopleNow']})" for t in guesses))
    if not hot and not guesses:
        lines.append("No Green activity on WOM in the last 24h.")
    stale = [p["name"] for p in s["players"] if p["stale"]]
    if stale:
        lines.append(f"_{len(stale)} Green players have not updated WOM in 24h+, so their recent work is hidden._")
    lines.append(f"Full board: <{SITE_URL_PLACEHOLDER}>")
    msg = "\n".join(lines)
    return msg[:1990]


if __name__ == "__main__":
    sys.exit(main())
