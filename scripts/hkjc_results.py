#!/usr/bin/env python3
"""Pull HKJC local results for every race in a hist.csv.

One official page per race (older dates redirect to the archive):

  https://racing.hkjc.com/zh-hk/local/information/localresults?RaceNo=N&Racecourse=HV|ST&racedate=YYYY/MM/DD

The results table supplies 沿途走位 (running_pos), 完成時間 (finish_time)
and 頭馬距離 (margin). Output is one row per horse and joins to hist.csv on
date + venue + race + hcode. hist.csv is never written.

Requests are sequential, with a 1–3s pause and retries on timeouts,
connection errors, and HTTP 429/5xx.

  python3 scripts/hkjc_results.py --hist data/hist.csv -o data/results/hkjc_results.csv
"""
from __future__ import annotations

import argparse
import csv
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
    "Mozilla/5.0 (compatible; results-research/1.0; "
    "+https://racing.hkjc.com/zh-hk/local/information/localresults)"
)
RESULTS = "https://racing.hkjc.com/zh-hk/local/information/localresults"
VENUE_LABEL = {"沙田": "ST", "跑馬地": "HV"}
MEETING_RE = re.compile(r"賽事日期:\s*(\d{2})/(\d{2})/(\d{4})\s*(沙田|跑馬地)")
GOING_RE = re.compile(r"場地狀況\s*:\s*(\S+)")
CSV_FIELDS = [
    "date",
    "venue",
    "race",
    "pos",
    "no",
    "horse",
    "hname",
    "hcode",
    "margin",
    "running_pos",
    "finish_time",
    "going",
    "source",
]
HEADER_FIELDS = {
    "名次": "pos",
    "馬號": "no",
    "馬名": "horse",
    "頭馬距離": "margin",
    "沿途走位": "running_pos",
    "完成時間": "finish_time",
}


class PageError(Exception):
    """The results page is not the meeting we asked for, or has no table."""


def fetch(url: str, timeout: int = 40, retries: int = 4) -> str:
    """GET url. Retry timeouts, connection errors, HTTP 429 and 5xx."""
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


def norm_date(value: str) -> str:
    text = value.strip().replace("/", "-")
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not match:
        raise ValueError(f"bad date: {value!r}")
    return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def split_horse(label: str) -> tuple[str, str, str]:
    raw = re.sub(r"\s+", " ", unescape(label)).strip()
    match = re.search(r"^(.*?)\s*\(([A-Z]\d+)\)\s*$", raw)
    if match:
        return raw, match.group(1).strip(), match.group(2)
    return raw, raw, ""


def results_url(date: str, venue: str, race: int) -> str:
    query = urllib.parse.urlencode(
        {"RaceNo": str(race), "Racecourse": venue, "racedate": date.replace("-", "/")}
    )
    return f"{RESULTS}?{query}"


def parse_results(html: str, date: str, venue: str, race: int) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    page = soup.get_text(" ", strip=True)
    meeting = MEETING_RE.search(page)
    if meeting is None:
        raise PageError("no 賽事日期 header")
    page_date = f"{meeting.group(3)}-{meeting.group(2)}-{meeting.group(1)}"
    page_venue = VENUE_LABEL[meeting.group(4)]
    if page_date != date or page_venue != venue:
        raise PageError(f"page is {page_date} {page_venue}, requested {date} {venue}")
    going_match = GOING_RE.search(page)
    going = going_match.group(1) if going_match else ""

    table = None
    header_index: dict[str, int] = {}
    for candidate in soup.find_all("table"):
        rows = candidate.find_all("tr")
        if not rows:
            continue
        labels = [squash(cell.get_text(" ", strip=True)) for cell in rows[0].find_all(["td", "th"])]
        if "沿途走位" in labels and "完成時間" in labels:
            table = candidate
            header_index = {label: i for i, label in enumerate(labels)}
            break
    if table is None:
        raise PageError("no results table")

    parsed: list[dict] = []
    for tr in table.find_all("tr")[1:]:
        cells = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        if len(cells) < len(header_index):
            continue

        def col(name: str) -> str:
            key = squash(name)
            index = header_index.get(key)
            if index is None or index >= len(cells):
                return ""
            return cells[index]

        horse_label = col("馬名")
        if horse_label in ("", "馬名"):
            continue
        full, hname, hcode = split_horse(horse_label)
        if not hcode:
            continue
        parsed.append(
            {
                "date": date,
                "venue": venue,
                "race": race,
                "pos": col("名次"),
                "no": col("馬號"),
                "horse": full,
                "hname": hname,
                "hcode": hcode,
                "margin": col("頭馬距離"),
                "running_pos": col("沿途走位"),
                "finish_time": col("完成時間"),
                "going": going,
                "source": "hkjc_localresults",
            }
        )
    if not parsed:
        raise PageError("results table had no horses")
    return parsed


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def races_from_hist(path: Path) -> list[tuple[str, str, int]]:
    found: set[tuple[str, str, int]] = set()
    for row in read_csv(path):
        venue = (row.get("venue") or "").strip().upper()
        if venue not in ("HV", "ST"):
            raise SystemExit(f"bad venue {venue!r} on {row.get('date')}")
        found.add((norm_date(row["date"]), venue, int(row["race"])))
    return sorted(found)


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    tmp.replace(path)


def _sort_key(row: dict) -> tuple:
    def num(value: object) -> int:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return 0

    return (str(row["date"]), str(row["venue"]), num(row["race"]), num(row["no"]))


def hcode_of(horse: str) -> str:
    match = re.search(r"\(([A-Z]\d+)\)", horse or "")
    return match.group(1) if match else ""


def runner_key_hist(row: dict) -> tuple[str, str, str, str]:
    return (
        norm_date(row["date"]),
        row["venue"].strip().upper(),
        str(int(row["race"])),
        hcode_of(row.get("horse") or ""),
    )


def runner_key_out(row: dict) -> tuple[str, str, str, str]:
    return (
        norm_date(row["date"]),
        row["venue"].strip().upper(),
        str(int(row["race"])),
        (row.get("hcode") or "").strip(),
    )


def join_stats(hist_rows: list[dict], out_rows: list[dict]) -> dict:
    out_keys = {runner_key_out(row) for row in out_rows}
    hist_keys = [runner_key_hist(row) for row in hist_rows]
    matched = sum(1 for key in hist_keys if key in out_keys)
    starters = [row for row in hist_rows if str(row.get("pos") or "").strip().isdigit()]
    starter_matched = sum(1 for row in starters if runner_key_hist(row) in out_keys)
    hist_key_set = set(hist_keys)
    out_matched = sum(1 for row in out_rows if runner_key_out(row) in hist_key_set)
    unmatched = []
    for row in hist_rows:
        key = runner_key_hist(row)
        if key not in out_keys:
            unmatched.append((*key, str(row.get("pos") or "").strip()))
    return {
        "hist_rows": len(hist_rows),
        "hist_matched": matched,
        "starter_rows": len(starters),
        "starter_matched": starter_matched,
        "out_rows": len(out_rows),
        "out_matched": out_matched,
        "unmatched": unmatched,
        "with_running": sum(1 for row in out_rows if row.get("running_pos")),
        "with_time": sum(1 for row in out_rows if row.get("finish_time")),
        "with_margin": sum(1 for row in out_rows if row.get("margin")),
    }


def _pct(num: int, den: int) -> str:
    if den == 0:
        return "n/a"
    return f"{num / den * 100:.2f}%"


def write_coverage(
    path: Path,
    *,
    hist_path: Path,
    races: list[tuple[str, str, int]],
    rows: list[dict],
    failures: list[dict],
    stats: dict,
    stopped: str,
) -> None:
    got = {(norm_date(row["date"]), row["venue"], int(row["race"])) for row in rows}
    lines = [
        "# HKJC 賽果覆蓋（沿途走位 / 完成時間 / 頭馬距離）",
        "",
        f"- hist：`{hist_path}`，{len(races)} 場",
        f"- 抓到：{len(got)} 場，{len(rows)} 行；失敗：{len(failures)}",
        (
            f"- 有沿途走位 {stats['with_running']} 行，有完成時間 {stats['with_time']} 行，"
            f"有頭馬距離 {stats['with_margin']} 行"
        ),
        (
            f"- 接合 date+venue+race+hcode：hist {stats['hist_matched']}/{stats['hist_rows']} "
            f"（{_pct(stats['hist_matched'], stats['hist_rows'])}）；"
            f"有名次 {stats['starter_matched']}/{stats['starter_rows']} "
            f"（{_pct(stats['starter_matched'], stats['starter_rows'])}）；"
            f"賽果行 {stats['out_matched']}/{stats['out_rows']} "
            f"（{_pct(stats['out_matched'], stats['out_rows'])}）"
        ),
        "- `regression/` 未讀呢啲欄。`hist.csv` 冇被改寫。",
        "",
    ]
    if stopped:
        lines.append(f"中途停：{stopped}")
        lines.append("")
    lines.append("## 失敗")
    lines.append("")
    if not failures:
        lines.append("冇。")
    else:
        for item in failures:
            lines.append(f"- {item['date']} {item['venue']} R{item['race']}: {item['error']}")
    unmatched = stats["unmatched"]
    lines.extend(["", "## 對唔上嘅 hist 行", ""])
    if not unmatched:
        lines.append("冇。")
    else:
        from collections import Counter

        counts = Counter(pos for *_key, pos in unmatched)
        lines.append(
            f"{len(unmatched)} 個鍵。名次："
            + "、".join(f"{pos}={n}" for pos, n in counts.most_common(12))
        )
        lines.append("")
        for date, venue, race, code, pos in unmatched[:20]:
            lines.append(f"- {date} {venue} R{race} {code} pos={pos}")
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def run(hist_path: Path, out: Path, report: Path, delay_min: float, delay_max: float) -> int:
    races = races_from_hist(hist_path)
    existing = read_csv(out)
    have = {(norm_date(row["date"]), row["venue"].strip().upper(), int(row["race"])) for row in existing}
    rows = list(existing)
    todo = [race for race in races if race not in have]
    print(f"hist races {len(races)}; already saved {len(races) - len(todo)}; fetching {len(todo)}", flush=True)
    failures: list[dict] = []
    stopped = ""
    consecutive_block = 0
    try:
        for index, (date, venue, race) in enumerate(todo, start=1):
            delay = random.uniform(delay_min, delay_max)
            print(f"sleep {delay:.1f}s", flush=True)
            time.sleep(delay)
            url = results_url(date, venue, race)
            print(f"[{index}/{len(todo)}] {date} {venue} R{race} {url}", flush=True)
            try:
                html = fetch(url)
                got = parse_results(html, date, venue, race)
            except PageError as exc:
                failures.append({"date": date, "venue": venue, "race": race, "error": str(exc)})
                print(f"FAIL {date} {venue} R{race}: {exc}", file=sys.stderr, flush=True)
                consecutive_block = 0
                continue
            except urllib.error.HTTPError as exc:
                failures.append(
                    {"date": date, "venue": venue, "race": race, "error": f"HTTP {exc.code}"}
                )
                print(f"FAIL {date} {venue} R{race}: HTTP {exc.code}", file=sys.stderr, flush=True)
                if exc.code == 429:
                    consecutive_block += 1
                else:
                    consecutive_block = 0
                if consecutive_block >= 5:
                    stopped = "five HTTP 429 responses in a row"
                    print(f"STOP {stopped}", file=sys.stderr, flush=True)
                    break
                continue
            except Exception as exc:
                failures.append(
                    {"date": date, "venue": venue, "race": race, "error": f"{type(exc).__name__}: {exc}"}
                )
                print(f"FAIL {date} {venue} R{race}: {exc}", file=sys.stderr, flush=True)
                consecutive_block = 0
                continue
            consecutive_block = 0
            rows.extend(got)
            rows.sort(key=_sort_key)
            write_csv(out, rows)
            print(f"  {len(got)} rows (total {len(rows)})", flush=True)
    finally:
        stats = join_stats(read_csv(hist_path), rows)
        write_coverage(
            report,
            hist_path=hist_path,
            races=races,
            rows=rows,
            failures=failures,
            stats=stats,
            stopped=stopped,
        )
        print(
            f"wrote {len(rows)} rows, {len({(r['date'], r['venue'], r['race']) for r in rows})} races -> {out}"
        )
        print(f"coverage -> {report}")
        print(
            f"join hist {stats['hist_matched']}/{stats['hist_rows']} "
            f"({_pct(stats['hist_matched'], stats['hist_rows'])}); "
            f"starters {stats['starter_matched']}/{stats['starter_rows']} "
            f"({_pct(stats['starter_matched'], stats['starter_rows'])}); "
            f"results {stats['out_matched']}/{stats['out_rows']} "
            f"({_pct(stats['out_matched'], stats['out_rows'])})"
        )
    return 0 if not failures and not stopped else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch HKJC running positions and finish times")
    parser.add_argument("--hist", required=True, help="hist.csv used to list date+venue+race")
    parser.add_argument("-o", "--out", default="data/results/hkjc_results.csv")
    parser.add_argument("--report", help="Coverage markdown (default: next to -o)")
    parser.add_argument("--delay-min", type=float, default=1.0)
    parser.add_argument("--delay-max", type=float, default=3.0)
    args = parser.parse_args(argv)
    if args.delay_min < 1 or args.delay_max < args.delay_min:
        raise SystemExit("--delay-min must be >= 1 and <= --delay-max")
    out = Path(args.out)
    report = Path(args.report) if args.report else out.with_name("coverage.md")
    return run(Path(args.hist), out, report, args.delay_min, args.delay_max)


if __name__ == "__main__":
    sys.exit(main())
