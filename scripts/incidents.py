#!/usr/bin/env python3
"""Pull HKJC 競賽事件報告 for one meeting into CSV.

Primary source (default): official RaceReportFull, one HTML page per race date.
  https://racing.hkjc.com/zh-hk/local/information/racereportfull?Date=YYYY/MM/DD

betsdb is horse-search only (no date/venue list API); use --source betsdb
with --horse NAME or --code K028.

Examples:
  python incidents.py 2026-11-11 HV
  python incidents.py --date 2026-11-11 --venue HV -o /workspace/incidents_20261111_HV.csv
  python incidents.py --list-dates
  python incidents.py --source betsdb --horse 東方魅影 -o /tmp/k028.csv
  python incidents.py --hist data/hist.csv -o data/incidents/incidents_hist.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path

from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (compatible; incident-research/1.0; "
    "+https://racing.hkjc.com/zh-hk/local/information/racereportfull)"
)
HKJC_REPORT = "https://racing.hkjc.com/zh-hk/local/information/racereportfull"
HKJC_DATELIST = (
    "https://racing.hkjc.com/racing/information/json/DateList/"
    "RacingIncidentReport.aspx?lang=zh-hk"
)
BETSDB_INDEX = "https://www.betsdb.com/hkjc-racing/public/"

VENUE_MAP = {"跑馬地": "HV", "沙田": "ST", "HV": "HV", "ST": "ST"}
CLS_MAP = {
    "第一班": "1", "第二班": "2", "第三班": "3", "第四班": "4", "第五班": "5",
    "一級賽": "G1", "二級賽": "G2", "三級賽": "G3", "四級賽": "G4",
    "新馬賽": "Griffins",
}

# Feature patterns: prior-start flags, applied to incident text.
FEATURE_PATTERNS = {
    # racing luck / trip trouble (classic form-discount candidates)
    "flag_trouble": re.compile(
        r"受困|未能望空|難以望空|受阻|擠迫|受緊迫|勒避|碰撞|互相觸碰|失蹄|收慢避開"
    ),
    # wide / no cover (energy-wasting trip; especially relevant at HV)
    "flag_wide": re.compile(r"沒有遮擋|走外疊|走大外疊|走第三疊"),
    # official vet / barrier-trial restrictions (stronger, rarer)
    "flag_vet": re.compile(
        r"必須通過獸醫檢驗|必須試閘|閘廂測試|不良於行|心律不正常|氣管內有很多血|"
        r"流鼻血|喘鳴|獸醫報告增補"
    ),
}

CSV_FIELDS = [
    "date", "venue", "race", "race_id", "race_name", "cls", "dist",
    "pos", "no", "horse", "hname", "hcode", "draw", "jockey", "incident",
    "flag_nil", "flag_trouble", "flag_wide", "flag_vet", "source",
]


def fetch(url: str, timeout: int = 40, retries: int = 4) -> str:
    """GET ``url``. Retry timeouts, connection errors, HTTP 429 and 5xx.

    Backoff is 2s, 4s, 8s, then 16s, plus a fraction of a second of jitter.
    Other HTTP errors (including 404) are not retried.
    """
    last: BaseException | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": UA, "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.8"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code not in (429, 500, 502, 503, 504):
                raise
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last = exc
        if attempt + 1 >= retries:
            break
        backoff = min(32.0, 2.0 ** (attempt + 1)) + random.uniform(0, 0.75)
        print(f"retry {attempt + 1}/{retries - 1} in {backoff:.1f}s: {last}", file=sys.stderr)
        time.sleep(backoff)
    assert last is not None
    raise last


def norm_date(s: str) -> str:
    s = s.strip().replace("/", "-")
    if re.fullmatch(r"\d{8}", s):
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if not m:
        raise SystemExit(f"bad date: {s!r} (use YYYY-MM-DD)")
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def split_horse(label: str) -> tuple[str, str, str]:
    """'包裝福星 (J454)' -> (full, name, code)."""
    raw = re.sub(r"\s+", " ", unescape(label)).strip()
    m = re.search(r"^(.*?)\s*\(([A-Z]\d+)\)\s*$", raw)
    if m:
        return raw, m.group(1).strip(), m.group(2)
    return raw, raw, ""


def feature_flags(text: str) -> dict[str, int]:
    t = text or ""
    flags = {k: int(bool(p.search(t))) for k, p in FEATURE_PATTERNS.items()}
    flags["flag_nil"] = int(bool(re.search(r"無特別報告", t)) and not any(
        flags[k] for k in ("flag_trouble", "flag_wide", "flag_vet")
    ))
    return flags


def parse_cls_dist(heading: str) -> tuple[str, str]:
    cls = ""
    for k, v in CLS_MAP.items():
        if k in heading:
            cls = v
            break
    dist = ""
    m = re.search(r"(\d{3,4})\s*米", heading)
    if m:
        dist = m.group(1)
    return cls, dist


def detect_page_venue(soup: BeautifulSoup) -> str:
    """Venue of this meeting, from the course link.

    Later sections (競賽事件報告增補) name other meetings, so a whole-page
    search for 跑馬地 / 沙田 mislabels Sha Tin days that mention Happy Valley.
    """
    for link in soup.select("a.local"):
        label = link.get_text(" ", strip=True)
        if "賽道" not in label and "跑道" not in label:
            continue
        if "跑馬地" in label:
            return "HV"
        if "沙田" in label:
            return "ST"
    return ""


def parse_reportfull(html: str, date: str, venue_filter: str | None) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    page_venue = detect_page_venue(soup)
    if venue_filter and page_venue and venue_filter != page_venue:
        raise SystemExit(
            f"venue mismatch: page is {page_venue}, requested {venue_filter}"
        )
    venue = venue_filter or page_venue or ""

    rows: list[dict] = []
    for p in soup.select("p.moreClum"):
        heading = p.get_text(" ", strip=True)
        m = re.search(r"第\s*(\d+)\s*場\s*\((\d+)\)", heading)
        if not m:
            continue
        race_no, race_id = int(m.group(1)), m.group(2)
        # race name is the middle span texts minus class/dist
        name = re.sub(r"第\s*\d+\s*場\s*\(\d+\)", "", heading)
        name = re.sub(r"(第.班|.*?級賽|新馬賽).*$", "", name)
        name = re.sub(r"\s+", " ", name).strip()
        cls, dist = parse_cls_dist(heading)
        table = p.find_next_sibling("table")
        if table is None or "rirr" not in (table.get("class") or []):
            table = p.find_next("table", class_=lambda c: c and "rirr" in c)
        if table is None:
            continue
        for tr in table.select("tbody tr"):
            tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            # 名次, 馬號, 綵衣, 馬名, 檔位, 騎師, 競賽事件
            if len(tds) < 7:
                continue
            pos, no, _silks, horse_lab, draw, jockey, incident = tds[0], tds[1], tds[2], tds[3], tds[4], tds[5], tds[6]
            if not no or horse_lab in ("馬名", ""):
                continue
            full, hname, hcode = split_horse(horse_lab)
            rec = {
                "date": date,
                "venue": venue,
                "race": race_no,
                "race_id": race_id,
                "race_name": name,
                "cls": cls,
                "dist": dist,
                "pos": pos.replace("\xa0", "").strip(),
                "no": no,
                "horse": full,
                "hname": hname,
                "hcode": hcode,
                "draw": draw,
                "jockey": re.sub(r"\s+", " ", jockey).strip(),
                "incident": re.sub(r"\s+", " ", incident).strip(),
                "source": "hkjc_racereportfull",
            }
            rec.update(feature_flags(rec["incident"]))
            rows.append(rec)
    return rows


def parse_betsdb_horse(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.results-table")
    if table is None:
        return []
    # header row may be unclosed; collect th texts
    headers = [th.get_text(" ", strip=True) for th in table.select("th")]
    # rows often omit </tr>; split on <tr
    raw = str(table)
    parts = re.split(r"<tr[^>]*>", raw, flags=re.I)[2:]  # skip thead chunk
    rows = []
    for part in parts:
        tds = BeautifulSoup("<tr>" + part, "lxml").find_all("td")
        if len(tds) < 8:
            continue
        texts = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in tds]
        # Date Course Race Class Dist Track Going Horse Pos Rating Jockey Trainer
        # Barrier CarryWt BodyWt RunningPos Time Odds Prediction Result Incident Params Conf
        def col(name, default=""):
            try:
                return texts[headers.index(name)]
            except (ValueError, IndexError):
                return default

        date = col("Date")
        course = col("Course")
        venue = VENUE_MAP.get(course, course)
        horse_lab = col("Horse")
        # "東方魅影 K028"
        hm = re.search(r"^(.*?)(?:\s+([A-Z]\d+))?$", horse_lab)
        hname = hm.group(1).strip() if hm else horse_lab
        hcode = (hm.group(2) or "") if hm else ""
        incident = col("Incident")
        # tooltip duplicates truncated+full; keep the longer unique tail
        if "..." in incident:
            a, _, b = incident.partition("...")
            incident = (b.strip() or a.strip())
        rec = {
            "date": date,
            "venue": venue,
            "race": int(col("Race No.") or col("Race") or 0) or "",
            "race_id": "",
            "race_name": "",
            "cls": CLS_MAP.get(col("Class"), col("Class")),
            "dist": col("Distance"),
            "pos": col("Pos").replace("\xa0", "").strip(),
            "no": "",
            "horse": f"{hname} ({hcode})".strip() if hcode else hname,
            "hname": hname,
            "hcode": hcode,
            "draw": col("Barrier"),
            "jockey": col("Jockey"),
            "incident": incident,
            "source": "betsdb_horse",
        }
        rec.update(feature_flags(rec["incident"]))
        rows.append(rec)
    return rows


def list_dates() -> list[str]:
    raw = fetch(HKJC_DATELIST)
    data = json.loads(raw)
    return [d.split("T")[0] for d in data["MeetingDateList"]]


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    tmp.replace(path)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def meetings_from_hist(path: Path) -> list[tuple[str, str]]:
    """Unique (YYYY-MM-DD, HV|ST) meetings in a hist.csv, oldest first."""
    rows = read_csv(path)
    if not rows or "date" not in rows[0] or "venue" not in rows[0]:
        raise SystemExit(f"{path} needs date and venue columns")
    found: set[tuple[str, str]] = set()
    for row in rows:
        date = norm_date(row["date"])
        venue = (row.get("venue") or "").strip().upper()
        if venue not in ("HV", "ST"):
            raise SystemExit(f"bad venue {venue!r} on {date}")
        found.add((date, venue))
    return sorted(found)


def _as_int(value: object) -> int:
    return int(str(value).strip())


def runner_key_hist(row: dict) -> tuple[str, str, str, str]:
    match = re.search(r"\(([A-Z]\d+)\)", row.get("horse") or "")
    code = match.group(1) if match else ""
    return (norm_date(row["date"]), row["venue"].strip().upper(), str(_as_int(row["race"])), code)


def runner_key_inc(row: dict) -> tuple[str, str, str, str]:
    return (
        norm_date(row["date"]),
        (row.get("venue") or "").strip().upper(),
        str(_as_int(row["race"])),
        (row.get("hcode") or "").strip(),
    )


def join_stats(hist_rows: list[dict], inc_rows: list[dict]) -> dict:
    """Match runners on date + venue + race + hcode.

    hist dates may be YYYYMMDD. hist horse codes sit in parentheses, including
    when a NBSP separates the name and the code.
    """
    inc_counts: dict[tuple[str, str, str, str], int] = {}
    for row in inc_rows:
        key = runner_key_inc(row)
        inc_counts[key] = inc_counts.get(key, 0) + 1
    hist_counts: dict[tuple[str, str, str, str], int] = {}
    for row in hist_rows:
        key = runner_key_hist(row)
        hist_counts[key] = hist_counts.get(key, 0) + 1
    hist_matched = sum(count for key, count in hist_counts.items() if key in inc_counts)
    inc_matched = sum(count for key, count in inc_counts.items() if key in hist_counts)
    starter_rows = 0
    starter_matched = 0
    unmatched_detail: list[tuple[str, str, str, str, str]] = []
    for row in hist_rows:
        key = runner_key_hist(row)
        pos = str(row.get("pos") or "").strip()
        matched = key in inc_counts
        if pos.isdigit():
            starter_rows += 1
            starter_matched += int(matched)
        if not matched:
            unmatched_detail.append((*key, pos))

    def by_race(counts: dict[tuple[str, str, str, str], int]) -> dict[tuple[str, str, str], set[str]]:
        grouped: dict[tuple[str, str, str], set[str]] = {}
        for date, venue, race, code in counts:
            grouped.setdefault((date, venue, race), set()).add(code)
        return grouped

    hist_races = by_race(hist_counts)
    inc_races = by_race(inc_counts)
    races_equal = sum(1 for race, codes in hist_races.items() if inc_races.get(race) == codes)
    return {
        "hist_rows": len(hist_rows),
        "hist_keys": len(hist_counts),
        "hist_matched": hist_matched,
        "inc_rows": len(inc_rows),
        "inc_keys": len(inc_counts),
        "inc_matched": inc_matched,
        "starter_rows": starter_rows,
        "starter_matched": starter_matched,
        "hist_races": len(hist_races),
        "races_equal": races_equal,
        "unmatched_hist": sorted(unmatched_detail),
        "unmatched_inc": sorted(key for key in inc_counts if key not in hist_counts),
        "dup_hist": sorted(key for key, count in hist_counts.items() if count > 1),
        "dup_inc": sorted(key for key, count in inc_counts.items() if count > 1),
    }


def flag_totals(rows: list[dict]) -> dict[str, int]:
    return {
        key: sum(int(row.get(key) or 0) for row in rows)
        for key in ("flag_trouble", "flag_wide", "flag_vet", "flag_nil")
    }


def _pct(num: int, den: int) -> str:
    if den == 0:
        return "n/a"
    return f"{num / den * 100:.2f}%"


def meeting_race_gaps(
    hist_rows: list[dict], inc_rows: list[dict]
) -> list[tuple[str, str, list[int], list[int], list[int]]]:
    """Races present on only one side of the date+venue join."""

    def races(rows: list[dict]) -> dict[tuple[str, str], set[int]]:
        grouped: dict[tuple[str, str], set[int]] = {}
        for row in rows:
            key = (norm_date(row["date"]), (row.get("venue") or "").strip().upper())
            grouped.setdefault(key, set()).add(_as_int(row["race"]))
        return grouped

    hist_races = races(hist_rows)
    inc_races = races(inc_rows)
    gaps = []
    for date, venue in sorted(set(hist_races) | set(inc_races)):
        only_inc = sorted(inc_races.get((date, venue), set()) - hist_races.get((date, venue), set()))
        only_hist = sorted(hist_races.get((date, venue), set()) - inc_races.get((date, venue), set()))
        if only_inc or only_hist:
            gaps.append(
                (date, venue, sorted(hist_races.get((date, venue), set())), only_inc, only_hist)
            )
    return gaps


def write_coverage(
    path: Path,
    *,
    hist_path: Path,
    meetings: list[tuple[str, str]],
    rows: list[dict],
    failures: list[dict],
    missing_dates: list[str],
    extra_dates: list[str],
    official: list[str],
    stats: dict,
    hist_rows: list[dict] | None = None,
) -> None:
    flags = flag_totals(rows)
    by_meeting: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        by_meeting.setdefault((norm_date(row["date"]), row["venue"]), []).append(row)
    failed = {(item["date"], item["venue"]): item["error"] for item in failures}
    lines = [
        "# 競賽事件報告覆蓋",
        "",
        f"- hist：`{hist_path}`，{len(meetings)} 個賽日"
        + (f"（{meetings[0][0]} 至 {meetings[-1][0]}）" if meetings else ""),
        f"- 官方 DateList：{len(official)} 個賽日"
        + (f"（{official[-1]} 至 {official[0]}）" if official else ""),
        f"- hist 日期唔喺 DateList：{len(missing_dates)}"
        + (f"（{', '.join(missing_dates)}）" if missing_dates else ""),
        f"- hist 日期範圍內、DateList 有而 hist 冇：{len(extra_dates)}"
        + (f"（{', '.join(extra_dates)}）" if extra_dates else ""),
        f"- 抓取成功：{len(by_meeting)} 個賽日，{len(rows)} 行；失敗：{len(failures)}",
        (
            f"- 旗標：trouble={flags['flag_trouble']} wide={flags['flag_wide']} "
            f"vet={flags['flag_vet']} nil={flags['flag_nil']}"
        ),
        (
            f"- 接合 date+venue+race+hcode：hist {stats['hist_matched']}/{stats['hist_rows']} "
            f"（{_pct(stats['hist_matched'], stats['hist_rows'])}）；"
            f"有名次（pos 係數字）{stats['starter_matched']}/{stats['starter_rows']} "
            f"（{_pct(stats['starter_matched'], stats['starter_rows'])}）；"
            f"事件行 {stats['inc_matched']}/{stats['inc_rows']} "
            f"（{_pct(stats['inc_matched'], stats['inc_rows'])}）；"
            f"馬匹組合完全一致嘅場次 {stats['races_equal']}/{stats['hist_races']}"
        ),
        "- `regression/` 未讀呢啲旗標。入模要用上一仗：`groupby(hcode).shift(1)`。",
        "",
    ]
    if stats["dup_hist"] or stats["dup_inc"]:
        lines.append(
            f"重複鍵：hist {len(stats['dup_hist'])}，事件 {len(stats['dup_inc'])}。"
        )
        lines.append("")
    if hist_rows is not None:
        from collections import Counter

        pos_counts = Counter(pos for *_rest, pos in stats["unmatched_hist"])
        gaps = meeting_race_gaps(hist_rows, rows)
        lines.extend([
            "## 點解唔係每行都對上",
            "",
            (
                f"hist 對唔上 {len(stats['unmatched_hist'])} 行，名次分佈："
                + ("、".join(f"{pos}={n}" for pos, n in pos_counts.most_common()) or "冇")
                + "。退出馬（WV）通常唔出現喺競賽事件報告。"
            ),
            "",
            (
                "有名次（`pos` 係數字）嘅 hist 行全部對上。"
                if stats["starter_rows"] and stats["starter_matched"] == stats["starter_rows"]
                else (
                    f"有名次嘅 hist 行對上 {stats['starter_matched']}/{stats['starter_rows']}。"
                )
            ),
            "",
        ])
        if not gaps:
            lines.append("每個賽日嘅場次兩邊一致。")
            lines.append("")
        else:
            lines.append(
                "下面賽日，事件報告有 hist 冇收嘅場（hist 尾段有幾個賽日只得頭幾場；"
                "2025-11-15 沙田第 8 場係整場作廢 VOID）："
            )
            lines.append("")
            lines.append("| date | venue | hist 場次 | 只喺事件報告 |")
            lines.append("|---|---|---|---|")
            for date, venue, hist_only, only_inc, _only_hist in gaps:
                lines.append(
                    f"| {date} | {venue} | {', '.join(map(str, hist_only)) or '—'} | "
                    f"{', '.join(map(str, only_inc)) or '—'} |"
                )
            lines.append("")
    lines.append("## 失敗")
    lines.append("")
    if not failures:
        lines.append("冇。")
    else:
        for item in failures:
            lines.append(f"- {item['date']} {item['venue']}: {item['error']}")
    lines.append("")
    lines.append("## 對唔上嘅 hist 行")
    lines.append("")
    unmatched_hist = stats["unmatched_hist"]
    if not unmatched_hist:
        lines.append("冇。")
    else:
        lines.append(f"{len(unmatched_hist)} 個鍵。頭 20 個：")
        lines.append("")
        for date, venue, race, code, pos in unmatched_hist[:20]:
            lines.append(f"- {date} {venue} R{race} {code} pos={pos}")
    lines.append("")
    lines.append("## 對唔上嘅事件行")
    lines.append("")
    unmatched_inc = stats["unmatched_inc"]
    if not unmatched_inc:
        lines.append("冇。")
    else:
        lines.append(f"{len(unmatched_inc)} 個鍵。頭 20 個：")
        lines.append("")
        for date, venue, race, code in unmatched_inc[:20]:
            lines.append(f"- {date} {venue} R{race} {code}")
    lines.append("")
    lines.append("## 逐個賽日")
    lines.append("")
    lines.append("| date | venue | rows | races | trouble | wide | vet | nil |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for date, venue in meetings:
        got = by_meeting.get((date, venue))
        if got is None:
            err = failed.get((date, venue), "missing")
            lines.append(f"| {date} | {venue} | FAIL |  |  |  |  | {err} |")
            continue
        totals = flag_totals(got)
        races = len({str(row["race"]) for row in got})
        lines.append(
            f"| {date} | {venue} | {len(got)} | {races} | {totals['flag_trouble']} | "
            f"{totals['flag_wide']} | {totals['flag_vet']} | {totals['flag_nil']} |"
        )
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _row_sort_key(row: dict) -> tuple:
    def num(value: object) -> int:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return 0

    return (str(row["date"]), str(row["venue"]), num(row["race"]), num(row["no"]))


def run_hist_batch(
    hist_path: Path,
    out: Path,
    report: Path,
    delay_min: float,
    delay_max: float,
) -> int:
    """Fetch each hist meeting sequentially. Sleep 1–3s between report pages."""
    meetings = meetings_from_hist(hist_path)
    if not meetings:
        raise SystemExit(f"no meetings in {hist_path}")
    official = list_dates()
    hist_dates = {date for date, _venue in meetings}
    official_set = set(official)
    missing_dates = sorted(hist_dates - official_set)
    span_lo, span_hi = meetings[0][0], meetings[-1][0]
    extra_dates = sorted(
        date for date in official_set if span_lo <= date <= span_hi and date not in hist_dates
    )
    print(
        f"hist meetings {len(meetings)} ({meetings[0][0]} {meetings[0][1]} -> "
        f"{meetings[-1][0]} {meetings[-1][1]})"
    )
    print(f"official datelist {len(official)} ({official[-1]} -> {official[0]})")
    print(f"hist dates missing from datelist: {len(missing_dates)} {missing_dates}")
    print(f"datelist dates inside hist span not in hist: {len(extra_dates)} {extra_dates}")

    existing = read_csv(out)
    have = {(norm_date(row["date"]), row["venue"].strip().upper()) for row in existing}
    rows = list(existing)
    todo = [(date, venue) for date, venue in meetings if (date, venue) not in have]
    print(f"already saved {len(meetings) - len(todo)} meetings, fetching {len(todo)}", flush=True)

    failures: list[dict] = []
    for index, (date, venue) in enumerate(todo, start=1):
        delay = random.uniform(delay_min, delay_max)
        print(f"sleep {delay:.1f}s", flush=True)
        time.sleep(delay)
        url = f"{HKJC_REPORT}?Date={date.replace('-', '/')}"
        print(f"[{index}/{len(todo)}] {date} {venue} {url}", flush=True)
        try:
            html = fetch(url)
            got = parse_reportfull(html, date, venue)
        except SystemExit as exc:
            failures.append({"date": date, "venue": venue, "error": str(exc)})
            print(f"FAIL {date} {venue}: {exc}", file=sys.stderr, flush=True)
            continue
        except Exception as exc:
            failures.append({"date": date, "venue": venue, "error": f"{type(exc).__name__}: {exc}"})
            print(f"FAIL {date} {venue}: {exc}", file=sys.stderr, flush=True)
            continue
        if not got:
            failures.append({"date": date, "venue": venue, "error": "no rows"})
            print(f"FAIL {date} {venue}: no rows", file=sys.stderr, flush=True)
            continue
        rows.extend(got)
        rows.sort(key=_row_sort_key)
        write_csv(out, rows)
        print(f"  {len(got)} rows (total {len(rows)})", flush=True)

    hist_rows = read_csv(hist_path)
    stats = join_stats(hist_rows, rows)
    write_coverage(
        report,
        hist_path=hist_path,
        meetings=meetings,
        rows=rows,
        failures=failures,
        missing_dates=missing_dates,
        extra_dates=extra_dates,
        official=official,
        stats=stats,
        hist_rows=hist_rows,
    )
    flags = flag_totals(rows)
    print(
        f"wrote {len(rows)} rows, {len({(r['date'], r['venue']) for r in rows})} meetings -> {out}"
    )
    print(f"coverage -> {report}")
    print(
        f"flags: trouble={flags['flag_trouble']} wide={flags['flag_wide']} "
        f"vet={flags['flag_vet']} nil={flags['flag_nil']}"
    )
    print(
        f"join hist {stats['hist_matched']}/{stats['hist_rows']} "
        f"({_pct(stats['hist_matched'], stats['hist_rows'])}); "
        f"incidents {stats['inc_matched']}/{stats['inc_rows']} "
        f"({_pct(stats['inc_matched'], stats['inc_rows'])}); "
        f"races equal {stats['races_equal']}/{stats['hist_races']}; "
        f"starters {stats['starter_matched']}/{stats['starter_rows']} "
        f"({_pct(stats['starter_matched'], stats['starter_rows'])})"
    )
    if failures:
        print(f"failures: {len(failures)}", file=sys.stderr)
        for item in failures:
            print(f"  {item['date']} {item['venue']}: {item['error']}", file=sys.stderr)
    return 0 if not failures else 1


def check_join(hist_path: Path, inc_path: Path, report: Path | None) -> int:
    hist_rows = read_csv(hist_path)
    inc_rows = read_csv(inc_path)
    stats = join_stats(hist_rows, inc_rows)
    print(
        f"join hist {stats['hist_matched']}/{stats['hist_rows']} "
        f"({_pct(stats['hist_matched'], stats['hist_rows'])}); "
        f"incidents {stats['inc_matched']}/{stats['inc_rows']} "
        f"({_pct(stats['inc_matched'], stats['inc_rows'])}); "
        f"races equal {stats['races_equal']}/{stats['hist_races']}"
    )
    if report is not None:
        meetings = meetings_from_hist(hist_path)
        write_coverage(
            report,
            hist_path=hist_path,
            meetings=meetings,
            rows=inc_rows,
            failures=[],
            missing_dates=[],
            extra_dates=[],
            official=[],
            stats=stats,
            hist_rows=hist_rows,
        )
        print(f"coverage -> {report}")
    show = stats["unmatched_hist"][:10]
    for date, venue, race, code, pos in show:
        print(f"unmatched hist {date} {venue} R{race} {code} pos={pos}")
    return 0 if stats["hist_matched"] == stats["hist_rows"] and stats["inc_matched"] == stats["inc_rows"] else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Fetch HKJC race incident reports to CSV")
    p.add_argument("date", nargs="?", help="Meeting date YYYY-MM-DD or YYYYMMDD")
    p.add_argument("venue", nargs="?", help="HV or ST (optional check against page)")
    p.add_argument("--date", dest="date_opt")
    p.add_argument("--venue", dest="venue_opt")
    p.add_argument("-o", "--out", help="Output CSV path")
    p.add_argument("--source", choices=("hkjc", "betsdb"), default="hkjc")
    p.add_argument("--horse", help="betsdb: search by horse name")
    p.add_argument("--code", help="betsdb: search by horse code, e.g. K028")
    p.add_argument("--list-dates", action="store_true", help="Print official meeting dates and exit")
    p.add_argument("--sleep", type=float, default=0.0, help="Optional delay before a single request (seconds)")
    p.add_argument("--hist", help="Batch-fetch every date+venue in this hist.csv")
    p.add_argument("--delay-min", type=float, default=1.0, help="Min seconds between batch requests (default 1)")
    p.add_argument("--delay-max", type=float, default=3.0, help="Max seconds between batch requests (default 3)")
    p.add_argument("--report", help="Coverage markdown path (default: next to -o)")
    p.add_argument(
        "--check-join",
        action="store_true",
        help="With --hist and -o, only score the date+venue+race+hcode join; no fetch",
    )
    args = p.parse_args(argv)

    if args.list_dates:
        dates = list_dates()
        print(f"{len(dates)} meetings: {dates[-1]} -> {dates[0]}")
        for d in dates:
            print(d)
        return 0

    if args.hist:
        if args.date or args.date_opt or args.venue or args.venue_opt:
            raise SystemExit("pass either a date or --hist, not both")
        if args.delay_min < 1 or args.delay_max < args.delay_min:
            raise SystemExit("--delay-min must be >= 1 and <= --delay-max")
        hist_path = Path(args.hist)
        out = Path(args.out) if args.out else Path("data/incidents/incidents_hist.csv")
        report = Path(args.report) if args.report else out.with_name("coverage.md")
        if args.check_join:
            return check_join(hist_path, out, report)
        return run_hist_batch(hist_path, out, report, args.delay_min, args.delay_max)

    date = args.date_opt or args.date
    venue = (args.venue_opt or args.venue or "").upper() or None
    if venue and venue not in ("HV", "ST"):
        raise SystemExit("venue must be HV or ST")

    if args.sleep:
        time.sleep(args.sleep)

    if args.source == "betsdb":
        if not (args.horse or args.code):
            raise SystemExit("betsdb source requires --horse or --code (no date/venue list API)")
        if args.code:
            q = urllib.parse.urlencode({"type": "code", "search": args.code})
        else:
            q = urllib.parse.urlencode({"type": "name", "search": args.horse})
        url = f"{BETSDB_INDEX}?{q}"
        html = fetch(url)
        rows = parse_betsdb_horse(html)
        default_out = Path(f"/workspace/incidents_betsdb_{args.code or args.horse}.csv")
    else:
        if not date:
            raise SystemExit("date required, e.g. python incidents.py 2026-11-11 HV")
        date = norm_date(date)
        url = f"{HKJC_REPORT}?Date={date.replace('-', '/')}"
        html = fetch(url)
        rows = parse_reportfull(html, date, venue)
        tag = f"{date.replace('-', '')}_{venue or 'ALL'}"
        default_out = Path(f"/workspace/incidents_{tag}.csv")

    out = Path(args.out) if args.out else default_out
    write_csv(out, rows)
    races = sorted({(r["date"], r["venue"], str(r["race"])) for r in rows})
    print(f"wrote {len(rows)} rows, {len(races)} races -> {out}")
    print(f"source url: {url}")
    if rows:
        n_trouble = sum(r["flag_trouble"] for r in rows)
        n_wide = sum(r["flag_wide"] for r in rows)
        n_vet = sum(r["flag_vet"] for r in rows)
        n_nil = sum(r["flag_nil"] for r in rows)
        print(f"flags: trouble={n_trouble} wide={n_wide} vet={n_vet} nil={n_nil}")
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
