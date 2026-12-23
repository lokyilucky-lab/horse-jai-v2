"""HKJC top-3 logistic regression for libby-horsejai.

The fitted target is an independent P(finish in the top 3) for each runner.
Evaluation uses a time cut on distinct dates. Scoring a future card refits on
the whole history, which is what the original one-file script did.

Training priors for a jockey or trainer exclude that calendar date, then shrink
toward the top-3 rate of the entire file (that global rate is a small leak of
future meetings into earlier rows). Last-three form inside the training frame
is shifted so the current race is not included. On a card scored after the
file, last-three form is the horse's latest three finishes in the file.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score

FEATURE_COLUMNS = [
    "lip",
    "drawr",
    "wt",
    "jockey_r",
    "trainer_r",
    "l3",
    "l3na",
    "dist",
    "cls",
    "fs",
    "hv",
]
ODDS_COLUMNS = ["lip", "fs"]
SHRINK_K = 20.0
L3_FILL = 7.0
DIST_FILL = 1400.0
DATE_FRACTION = 0.75
CLASS_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
TIP_MARKER = "初步貼士指數 賽日貼士指數"
TIP_ROW = re.compile(r"(\d{1,2}) (\S+) (\d{3}) (\S+) (\S+) (\d{1,2}) ([\d.]+) ")
# Spot checks baked into the original script. They are not a general quinella picker.
WATCH_PAIRS = {
    4: ((2, 6),),
    8: ((1, 8), (2, 8)),
    9: ((1, 6), (6, 9)),
}

HIST_COLUMNS = (
    ("date", "賽事日期。必須可以按時間排序。YYYY-MM-DD 或 YYYYMMDD（例如 20250907）都可以；唔好用 DD/MM/YYYY。"),
    ("venue", "馬場代碼。HV 先會當跑馬地（hv=1）；沙田請用 ST。"),
    ("race", "當日場次，同 date、venue 一齊識別一場。"),
    ("no", "馬號（當日出馬編號）。只用嚟數場內馬數，唔係註冊編號。"),
    ("horse", "馬名，格式「馬名 (註冊編號)」，例如「金鎗六十 (E486)」。括號前可以係普通空格或不斷行空格。括號前嘅名用來對近績；註冊編號唔入模。"),
    ("pos", "名次。1 係冠軍。『8 平頭馬』會讀做 8。WV、UR、PU、DNF、DISQ、WX 等冇名次嘅代號會整行丟棄。三甲標籤係 pos<=3。"),
    ("odds", "獨贏小數賠率，必須大過 0。特徵 lip 係 log(同場 1/odds 歸一化)。"),
    ("draw", "檔位，數字。特徵係檔位除以場內馬數。"),
    ("wt", "負磅（磅），數字。"),
    ("jockey", "騎師名。先驗只用嚴格早過當日嘅出賽，再向全體三甲率收窄（k=20）。"),
    ("trainer", "練馬師名。計法同騎師。"),
    ("dist", "途程（米）。空白當 1400。"),
    ("cls", "班次數字（1–5，或其他編碼，例如三級賽 0）。空白會令擬合失敗。"),
)


class ScaledLogistic:
    """L2 logistic regression on z-scored columns. Mean and std come from the fit rows."""

    def __init__(self, model, columns, mu, sd):
        self.model = model
        self.columns = list(columns)
        self.mu = mu
        self.sd = sd

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        scaled = (frame.loc[:, self.columns] - self.mu) / self.sd
        return self.model.predict_proba(scaled)[:, 1]


def print_columns() -> None:
    print("hist.csv 欄位（第一行係欄名，UTF-8）")
    for name, text in HIST_COLUMNS:
        print(f"  {name}: {text}")
    print("丟棄：pos、odds、draw、wt 有缺，或者 odds<=0。")
    print("horse 會拆成 hname（括號前）同 hcode（括號入面）。模型只用 hname 對近績。")


def load_hist(path: Path) -> pd.DataFrame:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"搵唔到歷史檔 {path}")
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig")
    except pd.errors.EmptyDataError as exc:
        raise ValueError(f"{path} 係空檔") from exc
    except pd.errors.ParserError as exc:
        raise ValueError(f"{path} 唔係有效 CSV：{exc}") from exc
    missing = [name for name, _text in HIST_COLUMNS if name not in frame.columns]
    if missing:
        raise ValueError(
            "歷史檔缺欄："
            + ", ".join(missing)
            + "。執行 python -m regression --columns 可以睇每欄點解。"
        )
    return frame


def finish_position(pos: pd.Series) -> pd.Series:
    """Numeric finishing place.

    A dead heat is stored as ``8 平頭馬`` and counts as 8th. Codes with no
    leading place (WV, UR, PU, DNF, DISQ, WX-A, …) stay missing and the row is dropped.
    """

    text = pos.astype("string").str.strip()
    numeric = pd.to_numeric(text, errors="coerce")
    leading = text.str.extract(r"^(\d+)", expand=False)
    return numeric.fillna(pd.to_numeric(leading, errors="coerce"))


def prepare_history(raw: pd.DataFrame, k: float = SHRINK_K) -> pd.DataFrame:
    """Turn a hist.csv frame into model rows. Does not mutate ``raw``."""

    missing = [name for name, _text in HIST_COLUMNS if name not in raw.columns]
    if missing:
        raise ValueError("歷史檔缺欄：" + ", ".join(missing))
    df = raw.copy()
    df["pos_n"] = finish_position(df["pos"])
    df["odds"] = pd.to_numeric(df["odds"], errors="coerce")
    df.loc[df["odds"] <= 0, "odds"] = np.nan
    df["wt"] = pd.to_numeric(df["wt"], errors="coerce")
    df["draw"] = pd.to_numeric(df["draw"], errors="coerce")
    df = df.dropna(subset=["pos_n", "odds", "draw", "wt"]).copy()
    if df.empty:
        raise ValueError("過濾後冇行。pos、odds、draw、wt 要有數字，而且 odds 要大過 0。")

    horse = df["horse"].astype("string")
    df["hcode"] = horse.str.extract(r"\((\w+)\)", expand=False)
    df["hname"] = horse.str.replace(r"\s*\(.*", "", regex=True)
    df["rid"] = df["date"].astype(str) + df["venue"].astype(str) + df["race"].astype(str)
    df = df.sort_values(["date", "race"], kind="mergesort").reset_index(drop=True)
    df["top3"] = (df["pos_n"] <= 3).astype(int)
    df["fs"] = df.groupby("rid")["no"].transform("count")
    df = add_market_features(df)

    base = float(df["top3"].mean())
    for key in ("jockey", "trainer"):
        df = df.merge(_shrunk_prior(df, key, base, k), on=["date", key], how="left")
        df[f"{key}_r"] = df[f"{key}_r"].fillna(base)

    # Same-day double runs are ordered by race number. One start per day is the normal case,
    # and then this matches a sort on horse name and date alone.
    df = df.sort_values(["hname", "date", "race"], kind="mergesort")
    previous = df.groupby("hname", sort=False)["pos_n"].transform(
        lambda finishes: finishes.shift(1).rolling(3, min_periods=1).mean()
    )
    df["l3"] = previous
    df["l3na"] = df["l3"].isna().astype(int)
    df["l3"] = df["l3"].fillna(L3_FILL)
    df["hv"] = (df["venue"] == "HV").astype(int)
    df["dist"] = pd.to_numeric(df["dist"], errors="coerce").fillna(DIST_FILL)
    df["cls"] = pd.to_numeric(df["cls"], errors="coerce")
    return df


def add_market_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ip"] = 1.0 / out["odds"]
    out["ipn"] = out["ip"] / out.groupby("rid")["ip"].transform("sum")
    out["lip"] = np.log(out["ipn"])
    out["drawr"] = out["draw"] / out["fs"]
    return out


def _shrunk_prior(df: pd.DataFrame, key: str, base: float, k: float) -> pd.DataFrame:
    """Top-3 rate using only earlier dates, shrunk toward ``base`` with strength ``k``."""

    daily = (
        df.groupby(["date", key])
        .agg(n=("top3", "size"), p=("top3", "sum"))
        .reset_index()
        .sort_values("date", kind="mergesort")
    )
    daily["cn"] = daily.groupby(key)["n"].cumsum() - daily["n"]
    daily["cp"] = daily.groupby(key)["p"].cumsum() - daily["p"]
    daily[f"{key}_r"] = (daily["cp"] + k * base) / (daily["cn"] + k)
    return daily[["date", key, f"{key}_r"]]


def time_split(df: pd.DataFrame, fraction: float = DATE_FRACTION):
    dates = sorted(df["date"].unique())
    if len(dates) < 2:
        raise ValueError("hist 至少要兩個不同日期，先可以做時間切分。")
    cut = dates[int(len(dates) * fraction)]
    train = df[df["date"] < cut].copy()
    test = df[df["date"] >= cut].copy()
    if train.empty or test.empty:
        raise ValueError(f"時間切分後訓練集或測試集係空。切分日係 {cut}。")
    return train, test, dates, cut


def fit_logistic(df: pd.DataFrame, columns: list[str]) -> ScaledLogistic:
    if df["top3"].nunique() < 2:
        raise ValueError("top3 只有一個類別，邏輯迴歸擬合唔到。")
    _assert_finite(df, columns, "擬合")
    model = LogisticRegression(C=1.0, max_iter=2000)
    mu = df[columns].mean()
    sd = df[columns].std() + 1e-9
    model.fit((df[columns] - mu) / sd, df["top3"])
    return ScaledLogistic(model, columns, mu, sd)


def _assert_finite(df: pd.DataFrame, columns: list[str], where: str) -> None:
    bad = []
    for column in columns:
        values = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(values).all():
            bad.append(column)
    if bad:
        raise ValueError(f"{where} 有缺值或無限大：{', '.join(bad)}")


def evaluate(df: pd.DataFrame) -> tuple[ScaledLogistic, ScaledLogistic]:
    """Print the time-split report, then refit on every row for scoring a later card."""

    train, test, dates, cut = time_split(df)
    fitted = {
        "odds-only": fit_logistic(train, ODDS_COLUMNS),
        "full": fit_logistic(train, FEATURE_COLUMNS),
    }
    columns = {"odds-only": ODDS_COLUMNS, "full": FEATURE_COLUMNS}
    for name in ("odds-only", "full"):
        for subset_name, subset in (("all", test), ("HV", test[test["hv"] == 1])):
            _print_metric(name, subset_name, subset, fitted[name], columns[name])

    full = fit_logistic(df, FEATURE_COLUMNS)
    odds = fit_logistic(df, ODDS_COLUMNS)
    coef = {
        column: float(np.round(weight, 3))
        for column, weight in zip(FEATURE_COLUMNS, full.model.coef_[0])
    }
    print("coef", coef)
    print(
        "train dates",
        dates[0],
        dates[-1],
        "races",
        int(df["rid"].nunique()),
        "HV races",
        int(df.loc[df["hv"] == 1, "rid"].nunique()),
        "test from",
        cut,
    )
    return full, odds


def _print_metric(name, subset_name, subset, model: ScaledLogistic, columns) -> None:
    n = len(subset)
    if n == 0 or subset["top3"].nunique() < 2:
        print(name, subset_name, n, "logloss n/a AUC n/a")
        return
    probability = model.predict(subset)
    print(
        name,
        subset_name,
        n,
        "logloss %.4f AUC %.4f" % (log_loss(subset["top3"], probability), roc_auc_score(subset["top3"], probability)),
    )


def shrinkage_tables(df: pd.DataFrame, k: float = SHRINK_K):
    base = float(df["top3"].mean())
    jockey = df.groupby("jockey").agg(n=("top3", "size"), p=("top3", "sum"))
    trainer = df.groupby("trainer").agg(n=("top3", "size"), p=("top3", "sum"))
    ordered = df.sort_values(["date", "race"], kind="mergesort")
    last = ordered.groupby("hname", sort=False).tail(3).groupby("hname", sort=False)["pos_n"].mean()
    return base, jockey, trainer, last, k


def score_race(race: dict, tables, full: ScaledLogistic, odds_model: ScaledLogistic) -> pd.DataFrame:
    base, jockey, trainer, last, k = tables
    runners = race["runners"]
    frame = pd.DataFrame(
        {
            "no": [runner["no"] for runner in runners],
            "hname": [runner["hname"] for runner in runners],
            "wt": [runner["wt"] for runner in runners],
            "trainer": [runner["trainer"] for runner in runners],
            "jockey": [runner["jockey"] for runner in runners],
            "draw": [runner["draw"] for runner in runners],
            "odds": [runner["odds"] for runner in runners],
        }
    )
    frame["rid"] = race["race"]
    frame["fs"] = float(len(frame))
    frame = add_market_features(frame)
    frame["dist"] = float(race["dist"])
    frame["cls"] = float(race["cls"])
    frame["hv"] = 1 if race["venue"] == "HV" else 0
    frame["jockey_r"] = _lookup_rate(frame["jockey"], jockey, base, k)
    frame["trainer_r"] = _lookup_rate(frame["trainer"], trainer, base, k)
    frame["l3"] = frame["hname"].map(last)
    frame["l3na"] = frame["l3"].isna().astype(int)
    frame["l3"] = frame["l3"].fillna(L3_FILL)

    raw_full = full.predict(frame)
    raw_odds = odds_model.predict(frame)
    frame["p_top3"] = raw_full
    frame["p_odds"] = raw_odds
    frame["pm"] = raw_full * 3.0 / raw_full.sum()
    frame["po"] = raw_odds * 3.0 / raw_odds.sum()
    frame["edge"] = frame["pm"] / frame["po"]
    return frame


def _lookup_rate(names: pd.Series, table: pd.DataFrame, base: float, k: float) -> pd.Series:
    rides = names.map(table["n"]) if len(table) else pd.Series(np.nan, index=names.index)
    wins = names.map(table["p"]) if len(table) else pd.Series(np.nan, index=names.index)
    return (wins.fillna(0) + k * base) / (rides.fillna(0) + k)


def qpl_counts(pm: np.ndarray, numbers: np.ndarray, n_sims: int = 20000, seed: int = 0) -> dict:
    """Gumbel scores on the scaled top-3 mass. Same transform as the original script."""

    if n_sims <= 0 or len(pm) < 2:
        return {}
    weights = np.asarray(pm, dtype=float)
    strength = np.log(weights / (1.0 - np.clip(weights, 1e-3, 0.99)))
    draw = np.random.default_rng(seed).gumbel(size=(n_sims, len(weights))) + strength
    top = np.argsort(-draw, axis=1)[:, : min(3, len(weights))]
    counts = {}
    for row in top:
        picked = [int(numbers[index]) for index in row]
        width = min(3, len(picked))
        for left, right in combinations(sorted(picked[:width]), 2):
            counts[(left, right)] = counts.get((left, right), 0) + 1
    return counts


def score_races(races, tables, full, odds_model, n_sims: int, seed: int) -> list[dict]:
    scored = []
    for race in races:
        frame = score_race(race, tables, full, odds_model)
        counts = qpl_counts(frame["pm"].to_numpy(), frame["no"].to_numpy(), n_sims=n_sims, seed=seed)
        best = sorted(counts.items(), key=lambda item: -item[1])[:5]
        qpl_top = [
            {"a": int(pair[0]), "b": int(pair[1]), "p": round(hits / n_sims, 6)}
            for pair, hits in best
        ] if n_sims else []
        watch = []
        for pair in WATCH_PAIRS.get(int(race["race"]), ()):
            key = tuple(sorted(int(number) for number in pair))
            probability = round(counts.get(key, 0) / n_sims, 6) if n_sims else None
            watch.append({"a": key[0], "b": key[1], "p": probability})
        scored.append(
            {
                "race": int(race["race"]),
                "dist": float(race["dist"]),
                "cls": float(race["cls"]),
                "hv": 1 if race["venue"] == "HV" else 0,
                "runners": frame,
                "qpl_top": qpl_top,
                "watch_pairs": watch,
                "n_sims": n_sims,
            }
        )
    return scored


def print_scores(scored: list[dict]) -> None:
    if not scored:
        return
    print("今日評分：p_top3 係獨立三甲概率；pm、po 係乘 3/合計 之後；edge = pm/po")
    pd.set_option("display.max_columns", 20)
    pd.set_option("display.width", 160)
    pd.set_option("display.unicode.east_asian_width", True)
    for race in scored:
        frame = race["runners"]
        dist = _plain_number(race["dist"])
        cls = _plain_number(race["cls"])
        print(f"\n== R{race['race']} {dist}m cls{cls} field {len(frame)}")
        show = frame.sort_values("pm", ascending=False)[
            ["no", "hname", "odds", "jockey", "draw", "l3", "pm", "po", "edge"]
        ]
        print(show.round(2).to_string(index=False))
        if race["n_sims"]:
            top = [(f"{item['a']}-{item['b']}", round(item["p"], 2)) for item in race["qpl_top"]]
            print("QPL top:", top)
            for item in race["watch_pairs"]:
                print("pair", (item["a"], item["b"]), None if item["p"] is None else round(item["p"], 3))


def scores_to_json(scored: list[dict], venue: str | None) -> dict:
    races = []
    for race in scored:
        runners = []
        ordered = race["runners"].sort_values("p_top3", ascending=False)
        for row in ordered.itertuples(index=False):
            runners.append(
                {
                    "no": int(row.no),
                    "name": None if pd.isna(row.hname) else str(row.hname),
                    "jockey": None if pd.isna(row.jockey) else str(row.jockey),
                    "odds": _round_finite(row.odds),
                    "draw": _round_finite(row.draw, 2),
                    "l3": _round_finite(row.l3),
                    "p_top3": _round_finite(row.p_top3),
                    "p_odds": _round_finite(row.p_odds),
                    "pm": _round_finite(row.pm),
                    "po": _round_finite(row.po),
                    "edge": _round_finite(row.edge),
                }
            )
        races.append(
            {
                "race": race["race"],
                "dist": race["dist"],
                "cls": race["cls"],
                "hv": race["hv"],
                "runners": runners,
                "qpl_top": race["qpl_top"],
                "watch_pairs": race["watch_pairs"],
            }
        )
    payload = {"model": "libby-horsejai-logistic-top3", "races": races}
    if venue:
        payload["venue"] = venue
    return payload


def _round_finite(value, ndigits: int = 6):
    value = float(value)
    if not np.isfinite(value):
        return None
    return round(value, ndigits)


def _plain_number(value) -> str:
    value = float(value)
    if value.is_integer():
        return str(int(value))
    return str(value)


def parse_tipster_html(path: Path) -> tuple[list[dict], int, int]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"搵唔到貼士頁 {path}")
    raw = path.read_text(encoding="utf-8", errors="ignore")
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))
    dist_match = re.search(r"(\d{3,4})米", text)
    class_match = re.search(r"第(.)班", text)
    if not dist_match or not class_match:
        raise ValueError(f"{path} 搵唔到途程或班次（需要例如 1200米、第四班）。")
    dist = int(dist_match.group(1))
    cls = CLASS_MAP.get(class_match.group(1), 0)
    segment = text[text.find(TIP_MARKER) :]
    segment = re.sub(r"[\s\xa0]+", " ", segment)
    found = TIP_ROW.findall(segment)
    if not found:
        raise ValueError(f"{path} 搵唔到排位行。需要「馬號 馬名 負磅 練馬師 騎師 檔位 賠率」，欄與欄之間係空白。")
    runners = [
        {
            "no": int(no),
            "name": name,
            "wt": float(wt),
            "trainer": trainer,
            "jockey": jockey,
            "draw": float(draw),
            "odds": float(odds),
        }
        for no, name, wt, trainer, jockey, draw, odds in found
    ]
    return runners, dist, cls


def load_tips(tips_dir: Path, start: int, end: int, venue: str) -> list[dict]:
    if start > end:
        raise ValueError("--tips-from 要細過或等於 --tips-to。")
    races = []
    for number in range(start, end + 1):
        runners, dist, cls = parse_tipster_html(Path(tips_dir) / f"tp{number}.html")
        races.append(
            normalize_race(
                {"race": number, "dist": dist, "cls": cls, "venue": venue, "runners": runners},
                venue,
            )
        )
    return races


def load_card(path: Path, default_venue: str) -> tuple[list[dict], str]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"搵唔到排位檔 {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} 唔係有效 JSON：{exc}") from exc
    if isinstance(data, dict):
        venue = str(data.get("venue") or default_venue)
        races = data.get("races")
        if not isinstance(races, list):
            raise ValueError("card JSON 嘅 races 要係陣列。")
    elif isinstance(data, list):
        venue = default_venue
        races = data
    else:
        raise ValueError("card JSON 要係物件或者陣列。")
    return [normalize_race(race, venue) for race in races], venue


def normalize_race(race: dict, default_venue: str) -> dict:
    if not isinstance(race, dict):
        raise ValueError("每一場都要係 JSON 物件。")
    race_no = race.get("race", race.get("n"))
    if race_no is None:
        raise ValueError("有場次冇 race 編號。")
    race_no = int(race_no)
    if "dist" not in race or race["dist"] is None:
        raise ValueError(f"第 {race_no} 場缺 dist。")
    cls_value = race.get("cls", None)
    if cls_value is None:
        cls_value = race.get("class", 0)
    if cls_value is None:
        cls_value = 0
    venue = str(race.get("venue") or default_venue)
    runners_in = race.get("runners")
    if not isinstance(runners_in, list) or not runners_in:
        raise ValueError(f"第 {race_no} 場冇 runners。")
    runners = []
    for row in runners_in:
        if not isinstance(row, dict):
            raise ValueError(f"第 {race_no} 場有跑者唔係物件。")
        name = _text(row.get("hname", row.get("name")))
        number = row.get("no", row.get("num"))
        if not name or number is None:
            raise ValueError(f"第 {race_no} 場有跑者缺馬號或馬名。")
        odds = _required_float(row, ("odds",), f"第 {race_no} 場 {name} 缺有效賠率。")
        if odds <= 0:
            raise ValueError(f"第 {race_no} 場 {name} 嘅賠率要大過 0。")
        runners.append(
            {
                "no": int(number),
                "hname": name,
                "jockey": _text(row.get("jockey")),
                "trainer": _text(row.get("trainer")),
                "draw": _required_float(row, ("draw",), f"第 {race_no} 場 {name} 缺檔位。"),
                "wt": _required_float(row, ("wt", "weight"), f"第 {race_no} 場 {name} 缺負磅。"),
                "odds": odds,
            }
        )
    return {
        "race": race_no,
        "dist": float(race["dist"]),
        "cls": float(cls_value),
        "venue": venue,
        "runners": runners,
    }


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and np.isnan(value):
        return ""
    return str(value).strip()


def _required_float(row: dict, keys: tuple[str, ...], message: str) -> float:
    for key in keys:
        if key not in row or row[key] is None:
            continue
        value = row[key]
        if isinstance(value, float) and np.isnan(value):
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            break
    raise ValueError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="libby-horsejai 三甲 logistic 迴歸",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "例子：\n"
            "  python -m regression --columns\n"
            "  python -m regression --hist data/hist.csv\n"
            "  python -m regression --hist data/hist.csv --tips-dir data/tips --venue HV\n"
            "  python -m regression --hist data/hist.csv --card libby-horsejai-card.json --export regression.json\n"
        ),
    )
    parser.add_argument("--hist", default="data/hist.csv", help="歷史賽果 CSV，預設 data/hist.csv")
    parser.add_argument("--columns", action="store_true", help="印出 hist.csv 欄位說明，然後退出")
    parser.add_argument("--tips-dir", default=None, help="含 tpN.html 嘅目錄。唔傳就唔讀貼士頁")
    parser.add_argument("--tips-from", type=int, default=4, help="貼士頁起始場次，預設 4")
    parser.add_argument("--tips-to", type=int, default=10, help="貼士頁結束場次，預設 10")
    parser.add_argument(
        "--venue",
        default="HV",
        help="貼士頁預設馬場。HV 設 hv=1（原腳本）。沙田卡用 ST。網頁匯出檔若寫咗 venue 就用檔入面嗰個",
    )
    parser.add_argument("--card", default=None, help="網頁匯出嘅排位 JSON，代替貼士頁")
    parser.add_argument("--export", default=None, help="寫出三甲概率 JSON，畀網頁載入")
    parser.add_argument("--sims", type=int, default=20000, help="位置Q Gumbel 模擬次數，原腳本係 20000")
    parser.add_argument("--seed", type=int, default=0, help="Gumbel 模擬亂數種子")
    return parser


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    args = build_parser().parse_args(argv)
    try:
        if args.columns:
            print_columns()
            return 0
        if args.card and args.tips_dir:
            raise ValueError("請只揀 --card 或者 --tips-dir 其中一個。")
        if args.sims < 0:
            raise ValueError("--sims 唔可以係負數。")
        raw = load_hist(Path(args.hist))
        print("rows", len(raw), "->", end=" ")
        history = prepare_history(raw)
        print(len(history))
        full, odds = evaluate(history)
        races = []
        export_venue = None
        if args.tips_dir:
            races.extend(load_tips(Path(args.tips_dir), args.tips_from, args.tips_to, args.venue))
            export_venue = args.venue
        if args.card:
            card_races, card_venue = load_card(Path(args.card), args.venue)
            races.extend(card_races)
            export_venue = card_venue
        if args.export and not races:
            raise ValueError("--export 需要 --card 或者 --tips-dir，如果唔係冇今日賽事可寫。")
        if races:
            tables = shrinkage_tables(history)
            scored = score_races(races, tables, full, odds, n_sims=args.sims, seed=args.seed)
            print_scores(scored)
            if args.export:
                payload = scores_to_json(scored, export_venue)
                destination = Path(args.export)
                if destination.parent and str(destination.parent) not in ("", "."):
                    destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                print("wrote", destination)
        return 0
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
