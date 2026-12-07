"""Fetch current-season Barcelona La Liga goals and assists from FotMob.

FotMob의 옛 팀 API(`/api/data/teams?id=...`)는 2026-12-01부터 `HTTP 401`을
돌려준다. 대신 공개 팀 페이지 HTML에 Next.js가 심어 두는 `__NEXT_DATA__`에서
같은 팀 데이터(선수·팀 통계 표 주소)를 읽고, 표 자체는 키 없이 열리는
`data.fotmob.com`에서 받는다. 페이지 구조가 바뀌어도 결과 수집이 막히지 않도록
이 스크립트는 워크플로에서 `continue-on-error`로 돌린다.
"""
from __future__ import annotations

import gzip
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data" / "processed" / "current_leaders.json"
TEAM_ID = 8634
TEAM_PAGE = f"https://www.fotmob.com/teams/{TEAM_ID}/overview/barcelona"
TEAM_URL = f"https://www.fotmob.com/api/data/teams?id={TEAM_ID}&ccode3=USA"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def fetch_bytes(url: str, attempts: int = 3, accept: str = "*/*") -> bytes:
    error = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": accept})
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                if raw.startswith(b"\x1f\x8b"):
                    raw = gzip.decompress(raw)
                return raw
        except Exception as exc:
            error = exc
            if attempt + 1 < attempts:
                time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"FotMob 다운로드 실패({url}): {error}") from error


def fetch_json(url: str, attempts: int = 3) -> dict:
    return json.loads(fetch_bytes(url, attempts, accept="application/json").decode("utf-8"))


def parse_team_page(html: str) -> dict:
    """팀 페이지 HTML의 `__NEXT_DATA__`에서 팀 데이터를 꺼낸다."""
    match = NEXT_DATA.search(html)
    if not match:
        raise ValueError("FotMob 팀 페이지에 __NEXT_DATA__가 없습니다")
    data = json.loads(match.group(1))
    fallback = (data.get("props") or {}).get("pageProps", {}).get("fallback") or {}
    team = fallback.get(f"team-{TEAM_ID}")
    if not isinstance(team, dict) or "stats" not in team:
        raise ValueError(f"FotMob 팀 페이지에 team-{TEAM_ID} 데이터가 없습니다")
    return team


def fetch_team() -> dict:
    """팀 데이터를 구한다. 공개 페이지 → 옛 API 순으로 시도한다."""
    errors = []
    try:
        return parse_team_page(fetch_bytes(TEAM_PAGE, accept="text/html").decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 — 다음 경로로 넘어간다
        errors.append(f" 페이지: {exc}")
    try:
        return fetch_json(TEAM_URL, attempts=2)
    except Exception as exc:  # noqa: BLE001
        errors.append(f" API: {exc}")
    raise RuntimeError("FotMob 팀 데이터 실패 —" + " /".join(errors))


def extract_stat(table: dict, stat_name: str) -> list[dict]:
    lists = table.get("TopLists", [])
    target = next((item for item in lists if item.get("StatName") == stat_name), None)
    if target is None:
        raise ValueError(f"FotMob {stat_name} 표가 없습니다")
    players = [
        {"Player": row["ParticipantName"], "value": int(row["StatValue"])}
        for row in target.get("StatList", []) if int(row.get("TeamId", 0)) == TEAM_ID
    ]
    players.sort(key=lambda row: (-row["value"], row["Player"]))
    if not players or players[0]["value"] < 0:
        raise ValueError(f"FotMob {stat_name} 바르셀로나 값이 없습니다")
    return players[:5]


def main() -> None:
    team = fetch_team()
    stats = team.get("stats", {}).get("players", [])
    urls = {item.get("name"): item.get("fetchAllUrl") for item in stats}
    if not urls.get("goals") or not urls.get("goal_assist"):
        raise ValueError("FotMob 팀 응답에 득점·도움 표 주소가 없습니다")
    goals = extract_stat(fetch_json(urls["goals"]), "goals")
    assists = extract_stat(fetch_json(urls["goal_assist"]), "goal_assist")
    payload = {"season": "2026/27", "source": "FotMob", "goals": goals, "assists": assists}
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if TARGET.exists() and TARGET.read_bytes() == encoded:
        print("득점·도움 리더 변경 없음")
        return
    temp = TARGET.with_suffix(".json.tmp")
    temp.write_bytes(encoded)
    temp.replace(TARGET)
    print(f"리더 갱신: 득점 {goals[0]['Player']} {goals[0]['value']} · "
          f"도움 {assists[0]['Player']} {assists[0]['value']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 — 외부 사이트 문제로 경기 결과 갱신을 막지 않는다
        # 이 스크립트는 경기 결과 워크플로의 한 단계다. FotMob 쪽이 막히거나
        # 페이지 구조가 바뀌어도 그 뒤의 결과 수집·커밋이 막히면 안 되므로,
        # 실패는 초록불 대신 경고 애노테이션으로 남기고 0으로 끝낸다.
        # (마지막으로 성공한 current_leaders.json을 그대로 둔다.)
        print(f"::warning title=득점·도움 리더 갱신 건너뜀::{exc}")
        raise SystemExit(0)
