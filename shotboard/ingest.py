"""NHL shots-on-goal ingestion for Shotboard. Python standard library only.

Source: NHL's public website feeds (undocumented; best-effort).
This module never substitutes fabricated records for failed requests.
"""
from __future__ import annotations

import concurrent.futures as futures
import datetime as dt
import json
import os
import random
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

BASE_URL = "https://api-web.nhle.com/v1"
NEW_YORK = ZoneInfo("America/New_York")
TEAMS = {
    "ANA": "Anaheim Ducks", "BOS": "Boston Bruins", "BUF": "Buffalo Sabres",
    "CAR": "Carolina Hurricanes", "CBJ": "Columbus Blue Jackets",
    "CGY": "Calgary Flames", "CHI": "Chicago Blackhawks", "COL": "Colorado Avalanche",
    "DAL": "Dallas Stars", "DET": "Detroit Red Wings", "EDM": "Edmonton Oilers",
    "FLA": "Florida Panthers", "LAK": "Los Angeles Kings", "MIN": "Minnesota Wild",
    "MTL": "Montreal Canadiens", "NJD": "New Jersey Devils",
    "NSH": "Nashville Predators", "NYI": "New York Islanders",
    "NYR": "New York Rangers", "OTT": "Ottawa Senators",
    "PHI": "Philadelphia Flyers", "PIT": "Pittsburgh Penguins",
    "SEA": "Seattle Kraken", "SJS": "San Jose Sharks",
    "STL": "St. Louis Blues", "TBL": "Tampa Bay Lightning",
    "TOR": "Toronto Maple Leafs", "UTA": "Utah Mammoth",
    "VAN": "Vancouver Canucks", "VGK": "Vegas Golden Knights",
    "WPG": "Winnipeg Jets", "WSH": "Washington Capitals",
}

class FetchError(Exception):
    pass

class NHLClient:
    def __init__(self, retries=3, timeout=18.0):
        self.retries, self.timeout = retries, timeout
    def get(self, route: str) -> Any:
        if not route.startswith("/") or ".." in route or "//" in route:
            raise ValueError("Invalid NHL route")
        url = BASE_URL + route
        request = urllib.request.Request(
            url, headers={"User-Agent": "ShotboardResearch/1.0 (personal, low-frequency)",
                          "Accept": "application/json"})
        last = None
        for attempt in range(self.retries):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    result = json.load(response)
                    if not isinstance(result, (dict, list)):
                        raise FetchError("Unexpected NHL response type")
                    return result
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError,
                    OSError, ValueError, json.JSONDecodeError) as exc:
                last = exc
                code = getattr(exc, "code", None)
                if code in (400, 401, 403, 404, 422):
                    break
                if attempt + 1 < self.retries:
                    time.sleep(min(5, 0.6 * (2 ** attempt) + random.uniform(0, .2)))
        raise FetchError(f"{route}: {type(last).__name__} ({getattr(last,'code','network')})")

def now_ny() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).astimezone(NEW_YORK)

def current_season(today: dt.date) -> int:
    # The next season is assigned beginning July, before preseason begins.
    start = today.year if today.month >= 7 else today.year - 1
    return int(f"{start}{start+1}")

def last_seasons(season: int, num: int = 3) -> list[int]:
    start = int(str(season)[:4])
    return [int(f"{year}{year+1}") for year in range(start, start-num, -1)]

def coerce_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("default") or value.get("en") or next(iter(value.values()), ""))
    return str(value or "")

def abbrev(value: Any) -> str:
    return coerce_text(value).strip().upper()

def parse_roster(payload: dict, team: str) -> list[dict]:
    records: list[dict] = []
    for group in ("forwards", "defensemen", "defense"):
        for row in payload.get(group, []) or []:
            try:
                pid = int(row["id"])
            except (ValueError, KeyError, TypeError):
                continue
            full = (coerce_text(row.get("firstName")) + " " + coerce_text(row.get("lastName"))).strip()
            if not full:
                continue
            records.append({"id": pid, "name": full, "team": team,
                            "position": row.get("positionCode", ""),
                            "headshot": row.get("headshot", "")})
    return records

def parse_game_log(payload: Any, season: int) -> list[dict]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = payload.get("gameLog")
        if rows is None:
            rows = payload.get("games", [])
    else:
        raise ValueError("Unsupported game log response")
    if not isinstance(rows, list):
        raise ValueError("gameLog is not an array")
    parsed = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            game_id = int(row["gameId"])
            date = str(row["gameDate"])[:10]
            dt.date.fromisoformat(date)
            # Missing shots are not the same as zero shots.
            shots_raw = row.get("shots")
            if isinstance(shots_raw, bool) or shots_raw is None:
                continue
            shots = int(shots_raw)
            if shots < 0:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        hr = abbrev(row.get("homeRoadFlag"))
        parsed[str(game_id)] = {
            "gameId": game_id, "date": date, "season": season,
            "team": abbrev(row.get("teamAbbrev")),
            "opp": abbrev(row.get("opponentAbbrev")),
            "ha": "H" if hr in ("H", "HOME") else "A" if hr in ("R", "A", "AWAY", "ROAD") else "?",
            "shots": shots, "toi": str(row.get("toi") or ""),
        }
    return sorted(parsed.values(), key=lambda row: (row["date"], row["gameId"]), reverse=True)

def parse_score_games(payload: Any, season: int) -> list[dict]:
    result = []
    for game in payload.get("games", []) if isinstance(payload, dict) else []:
        if game.get("gameType") != 2 or game.get("gameState") not in ("OFF", "FINAL"):
            continue
        home, away = game.get("homeTeam", {}), game.get("awayTeam", {})
        if not isinstance(home, dict) or not isinstance(away, dict):
            continue
        try:
            home_sog = int(home.get("sog") if home.get("sog") is not None else home["shotsOnGoal"])
            away_sog = int(away.get("sog") if away.get("sog") is not None else away["shotsOnGoal"])
            game_id = int(game["id"])
            date = str(game["gameDate"])[:10]
            dt.date.fromisoformat(date)
            home_code = abbrev(home.get("abbrev"))
            away_code = abbrev(away.get("abbrev"))
            if min(home_sog, away_sog) < 0 or not home_code or not away_code:
                continue
        except (KeyError, ValueError, TypeError):
            continue
        result.append({"gameId": game_id, "date": date, "season": season,
                       "home": home_code, "away": away_code,
                       "homeShots": home_sog, "awayShots": away_sog})
    return result

def parse_next_game(payload: Any, team: str, ref_dt: dt.datetime) -> dict | None:
    entries = payload.get("games", []) if isinstance(payload, dict) else []
    candidate = []
    for row in entries:
        try:
            if row.get("gameType") != 2:
                continue
            utc = str(row["startTimeUTC"]).replace("Z", "+00:00")
            start = dt.datetime.fromisoformat(utc)
            if start.tzinfo is None:
                start = start.replace(tzinfo=dt.timezone.utc)
            state = str(row.get("gameState") or "")
            if state in ("OFF", "FINAL"):
                continue
            if start < ref_dt - dt.timedelta(hours=5):
                continue
            home = abbrev((row.get("homeTeam") or {}).get("abbrev"))
            away = abbrev((row.get("awayTeam") or {}).get("abbrev"))
            opp = away if home == team else home if away == team else ""
            if not opp:
                continue
            candidate.append({"gameId": int(row["id"]), "startUTC": start.astimezone(dt.timezone.utc).isoformat(),
                              "opp": opp, "ha": "H" if home == team else "A", "state": state})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(candidate, key=lambda row: row["startUTC"])[0] if candidate else None

def load_state(path: Path) -> dict:
    if path.exists():
        try:
            obj = json.loads(path.read_text())
            if obj.get("version") == 1:
                return obj
        except (ValueError, OSError, AttributeError):
            pass
    return {"version": 1, "players": {}, "rosters_complete": [], "team_games": {},
            "score_dates": [], "schedule": {}, "current_roster": {}, "last_attempt": None, "last_clean_update": None}

def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    if path.exists() and path.read_text(encoding="utf-8") == data:
        return
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)

def batched_get(client, jobs: list[tuple[str, str]], workers: int):
    """Yield (key, payload, error) without any fake data on fetch failure."""
    with futures.ThreadPoolExecutor(max_workers=workers) as pool:
        mapping = {pool.submit(client.get, url): key for key, url in jobs}
        for future in futures.as_completed(mapping):
            key = mapping[future]
            try:
                yield (key, future.result(), None)
            except Exception as exc:
                yield (key, None, str(exc))

def date_range(first: dt.date, last: dt.date):
    d = first
    while d <= last:
        yield d
        d += dt.timedelta(days=1)

def update_all(data_dir: Path, client=None, today: dt.date | None=None,
               workers: int=5, history_seasons: int=3) -> dict:
    client = client or NHLClient()
    today = today or now_ny().date()
    season = current_season(today)
    seasons = last_seasons(season, history_seasons)
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    state_path = data_dir / "state.json"
    state = load_state(state_path)
    players = state["players"]
    error_msgs: list[str] = []
    roster_members: dict[str, set[int]] = {str(s): set() for s in seasons}
    active_ids: set[int] = set()
    current_roster = state.setdefault("current_roster", {})
    roster_jobs = [(f"{team}:{s}", f"/roster/{team}/{s}")
                   for s in seasons for team in TEAMS if f"{team}:{s}" not in state["rosters_complete"]]
    # Even when historical roster imports are cached, re-check active rosters daily.
    roster_jobs += [(f"{team}:current", f"/roster/{team}/current") for team in TEAMS]
    seen_rosters: set[str] = set()
    for key, payload, error in batched_get(client, roster_jobs, workers):
        if error:
            error_msgs.append(f"Roster {key}: {error}")
            continue
        team, s = key.split(":", 1)
        rows = parse_roster(payload, team)
        if len(rows) < 10:
            error_msgs.append(f"Roster {key}: missing or unexpectedly small skater roster ({len(rows)} skaters)")
            continue
        if s != "current":
            state["rosters_complete"].append(key)
        if s == "current":
            current_roster[team] = [p["id"] for p in rows]
        for p in rows:
            pid, ident = p["id"], str(p["id"])
            old = players.setdefault(ident, {"id": pid, "name": p["name"],
                       "team": team, "position": p["position"], "headshot": p["headshot"],
                       "seasons": {}, "loaded_seasons": [], "roster_seasons": []})
            # Newer roster data determines the most current team.
            if s == "current":
                old.update({x: p[x] for x in ("name", "team", "position", "headshot")})
                active_ids.add(pid)
            if s != "current":
                roster_members.setdefault(s, set()).add(pid)
                if s not in old.setdefault("roster_seasons", []):
                    old["roster_seasons"].append(s)
            elif str(season) not in old.setdefault("roster_seasons", []):
                old["roster_seasons"].append(str(season))
        seen_rosters.add(key)

    # Retain each team's last VERIFIED active roster separately after failures.
    # Never treat all players of a failed team as retired.
    active_ids = set().union(*(set(ids) for ids in current_roster.values())) if current_roster else set()
    if len(current_roster) < len(TEAMS):
        error_msgs.append(f"Active rosters only verified for {len(current_roster)} of {len(TEAMS)} teams")
    state["active_ids"] = sorted(active_ids)

    log_jobs: list[tuple[str, str]] = []
    for ident, player in players.items():
        previous = set(player.get("roster_seasons", []))
        for s in seasons:
            sstr = str(s)
            should_fetch = (sstr in previous or int(ident) in active_ids)
            if not should_fetch:
                continue
            if sstr != str(season) and sstr in player.get("loaded_seasons", []):
                continue
            log_jobs.append((f"{ident}:{sstr}", f"/player/{ident}/game-log/{sstr}/2"))
    loaded_logs = 0
    for key, payload, error in batched_get(client, log_jobs, workers):
        ident, sstr = key.split(":")
        if error:
            error_msgs.append(f"Game log {key}: {error}")
            continue
        try:
            rows = parse_game_log(payload, int(sstr))
        except Exception as exc:
            error_msgs.append(f"Game log {key}: {exc}")
            continue
        player = players[ident]
        prior = player.get("seasons", {}).get(sstr, [])
        if len(prior) > len(rows) and prior:
            error_msgs.append(f"Game log {key}: upstream returned fewer games ({len(rows)} vs {len(prior)}); retained verified history")
            continue
        player["seasons"][sstr] = rows
        if sstr not in player.setdefault("loaded_seasons", []):
            player["loaded_seasons"].append(sstr)
        loaded_logs += 1

    # Rescan the last 10 days to catch delayed official score corrections.
    first = dt.date(int(str(season)[:4]), 9, 1)
    score_dates = set(state["score_dates"])
    score_jobs = []
    for d in date_range(first, today):
        if d.isoformat() not in score_dates or d >= today - dt.timedelta(days=10):
            score_jobs.append((d.isoformat(), f"/score/{d.isoformat()}"))
    for key, payload, error in batched_get(client, score_jobs, workers):
        if error:
            error_msgs.append(f"Scores {key}: {error}")
            continue
        for record in parse_score_games(payload, season):
            state["team_games"][str(record["gameId"])] = record
        score_dates.add(key)
    state["score_dates"] = sorted(score_dates)

    schedule_jobs = [(team, f"/club-schedule-season/{team}/now") for team in TEAMS]
    ref = dt.datetime.combine(today, dt.time(12), tzinfo=NEW_YORK).astimezone(dt.timezone.utc)
    for team, payload, error in batched_get(client, schedule_jobs, workers):
        if error:
            error_msgs.append(f"Schedule {team}: {error}")
            continue
        candidate = parse_next_game(payload, team, ref)
        state["schedule"][team] = candidate

    state["last_attempt"] = now_iso
    state["season"] = season
    state["recent_errors"] = error_msgs[:25]
    if not error_msgs:
        state["last_clean_update"] = now_iso
    write_json(state_path, state)
    publish_public(state, data_dir, active_ids)
    return {"players": len(players), "active_players": len(active_ids), "game_logs_updated": loaded_logs,
            "score_days_requested": len(score_jobs), "failures": len(error_msgs),
            "first_errors": error_msgs[:5], "season": season}

def publish_public(state: dict, data_dir: Path, active_ids: set[int] | None = None):
    season = state.get("season") or current_season(now_ny().date())
    active_ids = active_ids or set(state.get("active_ids", []))
    season_s = str(season)
    team_events = {team: [] for team in TEAMS}
    for game in state["team_games"].values():
        if game.get("season") != season:
            continue
        home, away = game["home"], game["away"]
        if home in team_events:
            team_events[home].append({"date": game["date"], "opponent": away,
                                      "allowed": game["awayShots"], "gameId": game["gameId"]})
        if away in team_events:
            team_events[away].append({"date": game["date"], "opponent": home,
                                      "allowed": game["homeShots"], "gameId": game["gameId"]})
    for rows in team_events.values():
        rows.sort(key=lambda o: (o["date"], o["gameId"]), reverse=True)
    latest = []
    for ident, p in state["players"].items():
        try:
            curr_games = p.get("seasons", {}).get(season_s, [])
            active = int(ident) in active_ids
            recent = [{k: game.get(k) for k in ("gameId", "date", "shots", "opp", "ha", "toi", "team")}
                      for game in curr_games]
            latest.append({"id": p["id"], "name": p["name"], "team": p["team"],
                           "position": p["position"], "headshot": p.get("headshot", ""),
                           "active": active, "games": recent,
                           "loadedSeasons": sorted(p.get("loaded_seasons", []), reverse=True)})
            detail = {"id": p["id"], "name": p["name"], "team": p["team"],
                      "position": p["position"], "seasons": p.get("seasons", {})}
            write_json(data_dir / "players" / f"{ident}.json", detail)
        except (KeyError, ValueError, TypeError):
            continue
    latest.sort(key=lambda x: (not x["active"], x["name"].lower()))
    teams = {}
    for code, name in TEAMS.items():
        allowed = team_events[code]
        teams[code] = {"name": name, "sogAllowed": allowed,
                       "nextGame": state.get("schedule", {}).get(code)}
    index = {"schema": 1, "season": season, "generatedAt": state.get("last_attempt"),
             "lastCleanUpdate": state.get("last_clean_update"),
             "dataStatus": "partial" if state.get("recent_errors") else "ok",
             "failures": len(state.get("recent_errors", [])),
             "issues": state.get("recent_errors", [])[:5],
             "source": "NHL public web API", "players": latest, "teams": teams}
    write_json(data_dir / "index.json", index)
    write_json(data_dir / "health.json", {
        "generatedAt": index["generatedAt"], "dataStatus": index["dataStatus"],
        "players": len(latest), "activePlayers": sum(1 for p in latest if p["active"]),
        "teamSogSample": sum(len(t["sogAllowed"]) for t in teams.values()) // 2,
        "failures": index["failures"], "lastCleanUpdate": index["lastCleanUpdate"]})
