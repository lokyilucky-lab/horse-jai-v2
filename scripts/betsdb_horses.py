#!/usr/bin/env python3
"""Pull betsdb per-horse records with read-only GET searches.

For each horse code in hist.csv:

  GET https://www.betsdb.com/hkjc-racing/public/?type=code&search=<CODE>

Only that search URL is requested. This script never POSTs, never calls
fetch.php, and never follows update_*, training, or keyword links.

The 23-column results table is written to data/betsdb/betsdb_horses.csv.
Progress is checkpointed in data/betsdb/fetch_log.csv so a rerun skips
horses already fetched. A 403, 429, or captcha page stops the run.

Default pause between horses is 3–4.5s.

  python3 scripts/betsdb_horses.py --hist data/hist.csv -o data/betsdb/betsdb_horses.csv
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
from pathlib import Path

from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (compatible; betsdb-research/1.0; +https://www.betsdb.com/hkjc-racing/public/)"
SEARCH = "https://www.betsdb.com/hkjc-racing/public/"
VENUE_MAP = {"跑馬地": "HV", "沙田": "ST", "HV": "HV", "ST": "ST"}
EXPECTED = [
    "Date",
    "Course",
    "Race No.",
    "Class",
    "Distance",
    "Track",
    "Going",
    "Horse",
    "Pos",
    "Rating",
    "Jockey",
    "Trainer",
    "Barrier",
    "Carry Wt",
    "Body Wt",
    "Running Pos",
    "Time",
    "Win Odds",
    "Prediction",
    "Result",
    "Incident",
    "Parameters",
    "Confidence",
]
CSV_FIELDS = [
    "queried_code",
    "date",
    "course",
    "venue",
    "race",
    "cls",
    "dist",
    "track",
    "going",
    "horse",
    "hname",
    "hcode",
    "pos",
    "rating",
    "jockey",
    "trainer",
    "barrier",
    "carry_wt",
    "body_wt",
    "running_pos",
    "time",
    "odds",
    "prediction",
    "result",
    "incident",
    "parameters",
    "confidence",
]
LOG_FIELDS = ["code", "status", "rows", "error"]
BLOCK_MARKERS = (
    "cf-challenge",
    "cf-browser-verification",
    "captcha",
    "just a moment",
    "attention required",
    "access denied",
)


class Blocked(Exception):
    """The site refused the search. Stop rather than continue."""


def search_url(code: str) -> str:
    if not re.fullmatch(r"[A-Z]\d{2,4}", code):
        raise ValueError(f"refusing code {code!r}")
    query = urllib.parse.urlencode({"type": "code", "search": code})
    url = f"{SEARCH}?{query}"
    lowered = url.lower()
    if any(token in lowered for token in ("fetch.php", "update_", "training", "keyword")):
        raise RuntimeError(f"refusing url {url}")
    return url


def fetch_search(url: str, timeout: int = 40, retries: int = 4) -> str:
    """GET one search URL. 403, 429 and captcha pages raise Blocked."""
    last: BaseException | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "text/html",
                    "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.8",
                },
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            lowered = body.lower()
            if any(marker in lowered for marker in BLOCK_MARKERS):
                raise Blocked("captcha or block page")
            return body
        except Blocked:
            raise
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code in (403, 429):
                raise Blocked(f"HTTP {exc.code}") from exc
            if exc.code not in (500, 502, 503, 504):
                raise
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last = exc
        if attempt + 1 >= retries:
            break
        backoff = min(60.0, 4.0 * (2 ** attempt)) + random.uniform(0, 1.0)
        print(f"retry {attempt + 1}/{retries - 1} in {backoff:.1f}s: {last}", file=sys.stderr)
        time.sleep(backoff)
    assert last is not None
    raise last


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _cell(td, header: str) -> str:
    if header == "Incident":
        tip = td.select_one(".tooltip-text")
        if tip is not None:
            return _clean(tip.get_text(" ", strip=True))
        text = _clean(td.get_text(" ", strip=True))
        if "..." in text:
            _head, _, tail = text.partition("...")
            return tail.strip() or _head.strip()
        return text
    if header == "Parameters":
        tags = [_clean(tag.get_text(" ", strip=True)) for tag in td.select(".param-tag")]
        tags = [tag for tag in tags if tag]
        if tags:
            return " ".join(tags)
    if header == "Horse":
        name = td.select_one(".horse-name")
        code = td.select_one(".horse-code")
        if name is not None and code is not None:
            return f"{_clean(name.get_text(' ', strip=True))} {_clean(code.get_text(' ', strip=True))}"
    return _clean(td.get_text(" ", strip=True))


def parse_horse_page(html: str, queried_code: str) -> list[dict]:
    if "Horse Racing Incident Query System" not in html and "results-table" not in html:
        raise Blocked("response is not the betsdb search page")
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.results-table")
    if table is None:
        if re.search(r"\(0 records\)|No results|沒有", html, re.I):
            return []
        return []
    headers = [_clean(th.get_text(" ", strip=True)) for th in table.select("th")]
    missing = [name for name in EXPECTED if name not in headers]
    if missing:
        raise ValueError("missing columns: " + ", ".join(missing))
    index = {name: pos for pos, name in enumerate(headers)}
    parsed: list[dict] = []
    for tr in table.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < len(EXPECTED):
            continue

        def col(name: str) -> str:
            return _cell(tds[index[name]], name)

        horse_label = col("Horse")
        match = re.search(r"^(.*?)\s+([A-Z]\d+)\s*$", horse_label)
        if match:
            hname, hcode = match.group(1).strip(), match.group(2)
        else:
            hname, hcode = horse_label, queried_code
        course = col("Course")
        parsed.append(
            {
                "queried_code": queried_code,
                "date": col("Date"),
                "course": course,
                "venue": VENUE_MAP.get(course, course),
                "race": col("Race No."),
                "cls": col("Class"),
                "dist": col("Distance"),
                "track": col("Track"),
                "going": col("Going"),
                "horse": f"{hname} ({hcode})" if hcode else hname,
                "hname": hname,
                "hcode": hcode,
                "pos": col("Pos"),
                "rating": col("Rating"),
                "jockey": col("Jockey"),
                "trainer": col("Trainer"),
                "barrier": col("Barrier"),
                "carry_wt": col("Carry Wt"),
                "body_wt": col("Body Wt"),
                "running_pos": col("Running Pos"),
                "time": col("Time"),
                "odds": col("Win Odds"),
                "prediction": col("Prediction"),
                "result": col("Result"),
                "incident": col("Incident"),
                "parameters": col("Parameters"),
                "confidence": col("Confidence"),
            }
        )
    return parsed


def norm_date(value: str) -> str:
    text = value.strip().replace("/", "-")
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not match:
        raise ValueError(f"bad date: {value!r}")
    return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def codes_from_hist(path: Path) -> list[str]:
    found: set[str] = set()
    for row in read_csv(path):
        match = re.search(r"\(([A-Z]\d+)\)", row.get("horse") or "")
        if not match:
            raise SystemExit(f"horse has no code: {row.get('horse')!r}")
        found.add(match.group(1))
    return sorted(found)


def write_rows(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    tmp.replace(path)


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


def runner_key_out(row: dict) -> tuple[str, str, str, str] | None:
    venue = (row.get("venue") or "").strip().upper()
    if venue not in ("HV", "ST"):
        return None
    try:
        race = str(int(row["race"]))
        date = norm_date(row["date"])
    except (TypeError, ValueError):
        return None
    code = (row.get("hcode") or row.get("queried_code") or "").strip()
    if not code:
        return None
    return (date, venue, race, code)


def join_stats(hist_rows: list[dict], out_rows: list[dict]) -> dict:
    out_keys = set()
    for row in out_rows:
        key = runner_key_out(row)
        if key is not None:
            out_keys.add(key)
    hist_keys = [runner_key_hist(row) for row in hist_rows]
    hist_set = set(hist_keys)
    matched = sum(1 for key in hist_keys if key in out_keys)
    out_matched = sum(1 for row in out_rows if (key := runner_key_out(row)) is not None and key in hist_set)
    horses_hist = {key[3] for key in hist_keys}
    horses_hit = {key[3] for key in hist_keys if key in out_keys}
    return {
        "hist_rows": len(hist_rows),
        "hist_matched": matched,
        "out_rows": len(out_rows),
        "out_matched": out_matched,
        "horses": len(horses_hist),
        "horses_with_a_join": len(horses_hit),
    }


def _pct(num: int, den: int) -> str:
    if den == 0:
        return "n/a"
    return f"{num / den * 100:.2f}%"


def write_coverage(
    path: Path,
    *,
    hist_path: Path,
    codes: list[str],
    log_rows: list[dict],
    out_rows: list[dict],
    stats: dict,
    stopped: str,
) -> None:
    by_status: dict[str, int] = {}
    for row in log_rows:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
    failures = [row for row in log_rows if row["status"] in ("error", "blocked")]
    lines = [
        "# betsdb 馬匹紀錄覆蓋",
        "",
        "只做 GET `/?type=code&search=<CODE>`。冇 POST、冇 fetch.php、冇 update_／training／keyword。",
        "",
        f"- hist：`{hist_path}`，{len(codes)} 個馬匹編號",
        f"- 已處理：{len(log_rows)}；狀態 {by_status or '{}'}",
        f"- 行數：{len(out_rows)}",
        (
            f"- 接合 date+venue+race+hcode：hist {stats['hist_matched']}/{stats['hist_rows']} "
            f"（{_pct(stats['hist_matched'], stats['hist_rows'])}）；"
            f"betsdb 行 {stats['out_matched']}/{stats['out_rows']} "
            f"（{_pct(stats['out_matched'], stats['out_rows'])}）；"
            f"至少對上一次嘅馬 {stats['horses_with_a_join']}/{stats['horses']}"
        ),
        "- `regression/` 未讀呢啲欄。`hist.csv` 冇被改寫。",
        "",
    ]
    hist_rows = read_csv(hist_path)
    hist_keys = {runner_key_hist(row) for row in hist_rows}
    hist_races = {(key[0], key[1], key[2]) for key in hist_keys}
    if hist_rows:
        span_lo = min(key[0] for key in hist_keys)
        span_hi = max(key[0] for key in hist_keys)
    else:
        span_lo, span_hi = "", ""
    before = after = inside_missing_race = other = 0
    for row in out_rows:
        key = runner_key_out(row)
        if key is None or key in hist_keys:
            continue
        if span_lo and key[0] < span_lo:
            before += 1
        elif span_hi and key[0] > span_hi:
            after += 1
        elif (key[0], key[1], key[2]) not in hist_races:
            inside_missing_race += 1
        else:
            other += 1
    lines.extend([
        "## 點解 betsdb 行多過 hist",
        "",
        (
            f"對唔上 hist 嘅 betsdb 行：{before + after + inside_missing_race + other}。"
            f"早過 hist 第一日 {before}，遲過 hist 最後一日 {after}，"
            f"日子喺範圍內但該場唔喺 hist {inside_missing_race}，其他 {other}。"
        ),
        "",
    ])
    if stopped:
        lines.append(f"中途停：{stopped}")
        lines.append("")
    lines.append("## 失敗或被擋")
    lines.append("")
    if not failures:
        lines.append("冇。")
    else:
        for row in failures[:50]:
            lines.append(f"- {row['code']}: {row['status']} {row.get('error') or ''}")
        if len(failures) > 50:
            lines.append(f"- … 另外 {len(failures) - 50} 個")
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def run(
    hist_path: Path,
    out: Path,
    log_path: Path,
    report: Path,
    delay_min: float,
    delay_max: float,
) -> int:
    codes = codes_from_hist(hist_path)
    log_rows = read_csv(log_path)
    done = {row["code"] for row in log_rows if row["status"] in ("ok", "empty")}
    out_rows = read_csv(out)
    todo = [code for code in codes if code not in done]
    print(
        f"hist horses {len(codes)}; already fetched {len(codes) - len(todo)}; remaining {len(todo)}",
        flush=True,
    )
    stopped = ""
    exit_code = 0
    try:
        for index, code in enumerate(todo, start=1):
            delay = random.uniform(delay_min, delay_max)
            print(f"sleep {delay:.1f}s", flush=True)
            time.sleep(delay)
            url = search_url(code)
            print(f"[{index}/{len(todo)}] {code} {url}", flush=True)
            try:
                html = fetch_search(url)
                got = parse_horse_page(html, code)
            except Blocked as exc:
                log_rows.append({"code": code, "status": "blocked", "rows": 0, "error": str(exc)})
                write_rows(log_path, log_rows, LOG_FIELDS)
                stopped = f"{code}: {exc}"
                print(f"STOP {stopped}", file=sys.stderr, flush=True)
                exit_code = 2
                break
            except Exception as exc:
                log_rows.append(
                    {"code": code, "status": "error", "rows": 0, "error": f"{type(exc).__name__}: {exc}"}
                )
                write_rows(log_path, log_rows, LOG_FIELDS)
                print(f"FAIL {code}: {exc}", file=sys.stderr, flush=True)
                exit_code = 1
                continue
            status = "ok" if got else "empty"
            log_rows.append({"code": code, "status": status, "rows": len(got), "error": ""})
            out_rows = [row for row in out_rows if row.get("queried_code") != code]
            out_rows.extend(got)
            # CSV first, then the checkpoint, so a crash retries this horse
            # instead of skipping it with missing rows.
            write_rows(out, out_rows, CSV_FIELDS)
            write_rows(log_path, log_rows, LOG_FIELDS)
            print(f"  {len(got)} rows (total {len(out_rows)})", flush=True)
    finally:
        stats = join_stats(read_csv(hist_path), out_rows)
        write_coverage(
            report,
            hist_path=hist_path,
            codes=codes,
            log_rows=log_rows,
            out_rows=out_rows,
            stats=stats,
            stopped=stopped,
        )
        print(f"wrote {len(out_rows)} rows -> {out}")
        print(f"log -> {log_path}")
        print(f"coverage -> {report}")
        print(
            f"join hist {stats['hist_matched']}/{stats['hist_rows']} "
            f"({_pct(stats['hist_matched'], stats['hist_rows'])}); "
            f"betsdb {stats['out_matched']}/{stats['out_rows']} "
            f"({_pct(stats['out_matched'], stats['out_rows'])}); "
            f"horses {stats['horses_with_a_join']}/{stats['horses']}"
        )
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch betsdb horse records by code (GET only)")
    parser.add_argument("--hist", required=True)
    parser.add_argument("-o", "--out", default="data/betsdb/betsdb_horses.csv")
    parser.add_argument("--log", help="Checkpoint CSV (default: data/betsdb/fetch_log.csv next to -o)")
    parser.add_argument("--report", help="Coverage markdown (default: next to -o)")
    parser.add_argument("--delay-min", type=float, default=3.0)
    parser.add_argument("--delay-max", type=float, default=4.5)
    args = parser.parse_args(argv)
    if args.delay_min < 3 or args.delay_max < args.delay_min:
        raise SystemExit("--delay-min must be >= 3 and <= --delay-max")
    out = Path(args.out)
    log_path = Path(args.log) if args.log else out.with_name("fetch_log.csv")
    report = Path(args.report) if args.report else out.with_name("coverage.md")
    return run(Path(args.hist), out, log_path, report, args.delay_min, args.delay_max)


if __name__ == "__main__":
    sys.exit(main())
