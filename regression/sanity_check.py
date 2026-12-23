"""Synthetic-data checks for the top-3 logistic regression.

Run from the repository root:

    python -m regression.sanity_check
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from regression.model import (
    FEATURE_COLUMNS,
    HIST_COLUMNS,
    finish_position,
    fit_logistic,
    load_hist,
    normalize_race,
    parse_tipster_html,
    prepare_history,
    qpl_counts,
    score_races,
    scores_to_json,
    shrinkage_tables,
    time_split,
)

ROOT = Path(__file__).resolve().parents[1]


def synthetic_hist():
    rng = np.random.default_rng(1)
    dates = [f"2024-01-{day:02d}" for day in range(1, 29)]
    horses = [f"馬{i:02d} (H{i:03d})" for i in range(1, 21)]
    jockey_names = ["Good", "Bad", "Mid"]
    trainer_names = ["T1", "T2"]
    rows = []
    for day_index, date in enumerate(dates):
        shift = (day_index * 3) % len(horses)
        for race, venue in ((1, "HV"), (2, "ST")):
            field = [horses[(shift + (race - 1) * 8 + i) % len(horses)] for i in range(8)]
            odds = [2.0, 3.2, 4.5, 6.0, 8.5, 12.0, 18.0, 26.0]
            scores = []
            meta = []
            for i, horse in enumerate(field):
                jockey = jockey_names[i % 3]
                trainer = trainer_names[i % 2]
                boost = {"Good": 3.0, "Bad": -3.0, "Mid": 0.0}[jockey]
                scores.append((8 - i) + boost + float(rng.normal(0, 0.35)))
                meta.append((horse, jockey, trainer, odds[i], i + 1, 120 + i))
            place = [0] * 8
            for rank, idx in enumerate(np.argsort(-np.array(scores)), start=1):
                place[idx] = rank
            for i, (horse, jockey, trainer, price, draw, weight) in enumerate(meta):
                rows.append(
                    {
                        "date": date,
                        "venue": venue,
                        "race": race,
                        "no": draw,
                        "horse": horse,
                        "pos": place[i],
                        "odds": price,
                        "draw": draw,
                        "wt": weight,
                        "jockey": jockey,
                        "trainer": trainer,
                        "dist": 1200 if race == 1 else 1650,
                        "cls": 4 if race == 1 else 2,
                    }
                )
    raw = pd.DataFrame(rows)
    raw.loc[(raw["date"] == dates[0]) & (raw["race"] == 1) & (raw["no"] == 1), "dist"] = np.nan
    withdrawn = {
        "date": dates[0],
        "venue": "HV",
        "race": 1,
        "no": 99,
        "horse": "退出馬 (X999)",
        "pos": "WV",
        "odds": 10,
        "draw": 9,
        "wt": 120,
        "jockey": "Mid",
        "trainer": "T1",
        "dist": 1200,
        "cls": 4,
    }
    raw = pd.concat([raw, pd.DataFrame([withdrawn])], ignore_index=True)
    return raw, dates


def reference_prepare(raw: pd.DataFrame) -> pd.DataFrame:
    """Compact form of the original script, used only to check the cleanup did not drift."""

    df = raw.copy()
    df["pos_n"] = pd.to_numeric(df["pos"], errors="coerce")
    df["odds"] = pd.to_numeric(df["odds"], errors="coerce")
    df["wt"] = pd.to_numeric(df["wt"], errors="coerce")
    df["draw"] = pd.to_numeric(df["draw"], errors="coerce")
    df = df.dropna(subset=["pos_n", "odds", "draw", "wt"])
    df["hcode"] = df["horse"].str.extract(r"\((\w+)\)")
    df["hname"] = df["horse"].str.replace(r"\s*\(.*", "", regex=True)
    df["rid"] = df["date"].astype(str) + df["venue"] + df["race"].astype(str)
    df = df.sort_values(["date", "race"]).reset_index(drop=True)
    df["top3"] = (df["pos_n"] <= 3).astype(int)
    df["fs"] = df.groupby("rid")["no"].transform("count")

    def feats(frame):
        frame = frame.copy()
        frame["ip"] = 1 / frame["odds"]
        frame["ipn"] = frame["ip"] / frame.groupby("rid")["ip"].transform("sum")
        frame["lip"] = np.log(frame["ipn"])
        frame["drawr"] = frame["draw"] / frame["fs"]
        return frame

    df = feats(df)

    def prior_rate(key, k=20):
        grouped = (
            df.groupby(["date", key]).agg(n=("top3", "size"), p=("top3", "sum")).reset_index().sort_values("date")
        )
        grouped["cn"] = grouped.groupby(key)["n"].cumsum() - grouped["n"]
        grouped["cp"] = grouped.groupby(key)["p"].cumsum() - grouped["p"]
        base = df["top3"].mean()
        grouped[key + "_r"] = (grouped["cp"] + k * base) / (grouped["cn"] + k)
        return grouped[["date", key, key + "_r"]]

    for key in ("jockey", "trainer"):
        df = df.merge(prior_rate(key), on=["date", key], how="left")
    df = df.sort_values(["hname", "date"])
    df["l3"] = df.groupby("hname")["pos_n"].transform(lambda finishes: finishes.shift(1).rolling(3, min_periods=1).mean())
    df["l3na"] = df["l3"].isna().astype(int)
    df["l3"] = df["l3"].fillna(7)
    df["hv"] = (df["venue"] == "HV").astype(int)
    df["dist"] = df["dist"].fillna(1400)
    return df


def reference_fit(df, columns):
    model = LogisticRegression(C=1.0, max_iter=2000)
    mu = df[columns].mean()
    sd = df[columns].std() + 1e-9
    model.fit((df[columns] - mu) / sd, df["top3"])
    return model.coef_[0], (df[columns] - mu) / sd


def _text(series):
    return ["" if pd.isna(value) else str(value) for value in series.tolist()]


def _aligned(frame):
    return frame.set_index(["date", "venue", "race", "no"]).sort_index()


def check_matches_reference(raw, prepared):
    reference = _aligned(reference_prepare(raw))
    ours = _aligned(prepared)
    assert reference.index.equals(ours.index), "row keys differ from the original pipeline"
    assert _text(ours["hname"]) == _text(reference["hname"])
    assert _text(ours["hcode"]) == _text(reference["hcode"])
    for column in FEATURE_COLUMNS + ["top3", "ipn", "pos_n"]:
        left = ours[column].to_numpy(dtype=float)
        right = reference[column].to_numpy(dtype=float)
        delta = np.nanmax(np.abs(left - right))
        assert delta <= 1e-8, f"{column} drifted by {delta}"

    train, _test, _dates, cut = time_split(prepared)
    ref_train = reference_prepare(raw)
    ref_train = ref_train[ref_train["date"] < cut]
    ours_coef = fit_logistic(train, FEATURE_COLUMNS).model.coef_[0]
    ref_coef, _scaled = reference_fit(ref_train, FEATURE_COLUMNS)
    delta = np.max(np.abs(ours_coef - ref_coef))
    assert delta <= 1e-5, f"coefficients drifted by {delta}"


def check_history_rules(raw, dates, prepared):
    assert len(raw) == 28 * 2 * 8 + 1
    assert len(prepared) == 28 * 2 * 8
    assert "X999" not in set(_text(prepared["hcode"]))
    assert set(prepared["fs"].unique()) == {8}
    sums = prepared.groupby("rid")["ipn"].sum()
    assert np.allclose(sums, 1.0)

    base = float(prepared["top3"].mean())
    first = prepared[prepared["date"] == dates[0]]
    assert np.allclose(first["jockey_r"], base)
    assert np.allclose(first["trainer_r"], base)

    day1 = prepared[prepared["date"] == dates[0]]
    good = day1[day1["jockey"] == "Good"]
    expected = (good["top3"].sum() + 20 * base) / (len(good) + 20)
    day2 = prepared[(prepared["date"] == dates[1]) & (prepared["jockey"] == "Good")]
    assert len(day2) > 0
    assert np.allclose(day2["jockey_r"], expected)

    last_day = prepared[prepared["date"] == dates[-1]]
    good_rate = last_day.loc[last_day["jockey"] == "Good", "jockey_r"].mean()
    bad_rate = last_day.loc[last_day["jockey"] == "Bad", "jockey_r"].mean()
    assert good_rate > bad_rate + 0.05, (good_rate, bad_rate)

    named = prepared[prepared["hcode"] == "H001"]
    assert len(named) >= 4
    assert set(named["hname"]) == {"馬01"}
    ordered = named.sort_values(["date", "race"])
    positions = ordered["pos_n"].to_numpy(dtype=float)
    assert ordered["l3na"].iloc[0] == 1
    assert ordered["l3"].iloc[0] == 7
    for index in range(1, len(ordered)):
        window = positions[max(0, index - 3) : index]
        assert abs(float(ordered["l3"].iloc[index]) - window.mean()) < 1e-9
        assert int(ordered["l3na"].iloc[index]) == 0

    blank = prepared[(prepared["date"] == dates[0]) & (prepared["race"] == 1) & (prepared["no"] == 1)]
    assert float(blank["dist"].iloc[0]) == 1400
    others = prepared[(prepared["date"] == dates[0]) & (prepared["race"] == 1) & (prepared["no"] != 1)]
    assert (others["dist"] == 1200).all()
    assert set(prepared.loc[prepared["venue"] == "HV", "hv"].unique()) == {1}
    assert set(prepared.loc[prepared["venue"] == "ST", "hv"].unique()) == {0}

    train, test, split_dates, cut = time_split(prepared)
    assert cut == split_dates[int(len(split_dates) * 0.75)]
    assert train["date"].max() < cut <= test["date"].min()
    assert set(train["date"]).isdisjoint(set(test["date"]))
    probability = fit_logistic(train, FEATURE_COLUMNS).predict(test)
    assert np.isfinite(probability).all()
    assert roc_auc_score(test["top3"], probability) > 0.7

    broken = raw.drop(columns=["trainer"])
    try:
        prepare_history(broken)
    except ValueError as exc:
        assert "trainer" in str(exc)
    else:
        raise AssertionError("missing trainer column should fail")

    nonpositive = raw.iloc[:20].copy()
    nonpositive.loc[nonpositive.index[0], "odds"] = 0
    nonpositive.loc[nonpositive.index[1], "odds"] = -3
    assert len(prepare_history(nonpositive)) == len(nonpositive) - 2

    try:
        time_split(prepared[prepared["date"] == dates[0]])
    except ValueError:
        pass
    else:
        raise AssertionError("one date should not form a time split")


def check_place_codes():
    places = finish_position(pd.Series(["1", "8 平頭馬", "10 平頭馬", "WV", "WV-A", "UR", "PU", "DNF", "DISQ", "WX-A"]))
    assert list(places.iloc[:3].astype(float)) == [1.0, 8.0, 10.0]
    assert places.iloc[3:].isna().all()
    raw = pd.DataFrame(
        [
            {
                "date": "2024-01-01",
                "venue": "HV",
                "race": 1,
                "no": 1,
                "horse": "甲馬\xa0(A1)",
                "pos": "8 平頭馬",
                "odds": 5,
                "draw": 2,
                "wt": 120,
                "jockey": "J",
                "trainer": "T",
                "dist": 1200,
                "cls": 4,
            },
            {
                "date": "2024-01-01",
                "venue": "HV",
                "race": 1,
                "no": 2,
                "horse": "乙馬 (A2)",
                "pos": "WV",
                "odds": "---",
                "draw": "---",
                "wt": 118,
                "jockey": "J",
                "trainer": "T",
                "dist": 1200,
                "cls": 4,
            },
            {
                "date": "2024-01-02",
                "venue": "ST",
                "race": 1,
                "no": 1,
                "horse": "甲馬\xa0(A1)",
                "pos": 2,
                "odds": 3,
                "draw": 1,
                "wt": 120,
                "jockey": "J",
                "trainer": "T",
                "dist": 1200,
                "cls": 4,
            },
        ]
    )
    out = prepare_history(raw)
    assert len(out) == 2
    assert set(out["hname"]) == {"甲馬"}
    assert set(out["hcode"].dropna()) == {"A1"}
    first = out[out["date"] == "2024-01-01"].iloc[0]
    second = out[out["date"] == "2024-01-02"].iloc[0]
    assert float(first["pos_n"]) == 8
    assert int(first["top3"]) == 0
    assert float(second["l3"]) == 8
    assert int(second["l3na"]) == 0


def check_card_and_tips(prepared):
    counts = qpl_counts(np.array([0.8, 0.5, 0.4, 0.3]), np.array([4, 1, 8, 2]), n_sims=500, seed=0)
    assert counts == qpl_counts(np.array([0.8, 0.5, 0.4, 0.3]), np.array([4, 1, 8, 2]), n_sims=500, seed=0)
    assert sum(counts.values()) == 500 * 3

    full = fit_logistic(prepared, FEATURE_COLUMNS)
    odds = fit_logistic(prepared, ["lip", "fs"])
    tables = shrinkage_tables(prepared)
    base = float(prepared["top3"].mean())
    horses = prepared[prepared["hname"] == "馬01"].sort_values(["date", "race"])
    expected_l3 = float(horses["pos_n"].tail(3).mean())
    card = {
        "race": 4,
        "dist": 1400,
        "cls": 3,
        "venue": "ST",
        "runners": [
            {
                "no": index + 1,
                "name": "神秘新馬" if index == 7 else f"馬{index + 1:02d}",
                "jockey": "Good" if index == 0 else "Nobody",
                "trainer": "T1" if index == 0 else "Nobody",
                "draw": index + 1,
                "wt": 120 + index,
                "odds": [2.2, 3.4, 5.0, 7.0, 9.0, 12.0, 16.0, 22.0][index],
            }
            for index in range(8)
        ],
    }
    scored = score_races([normalize_race(card, "ST")], tables, full, odds, n_sims=300, seed=0)[0]
    frame = scored["runners"]
    assert abs(float(frame["pm"].sum()) - 3) < 1e-8
    assert abs(float(frame["po"].sum()) - 3) < 1e-8
    assert np.allclose(frame["edge"], frame["pm"] / frame["po"])
    assert ((frame["p_top3"] > 0) & (frame["p_top3"] < 1)).all()
    assert set(frame["hv"].unique()) == {0}
    known = frame[frame["hname"] == "馬01"].iloc[0]
    assert abs(float(known["l3"]) - expected_l3) < 1e-9
    assert int(known["l3na"]) == 0
    debut = frame[frame["hname"] == "神秘新馬"].iloc[0]
    assert float(debut["l3"]) == 7 and int(debut["l3na"]) == 1
    good = prepared[prepared["jockey"] == "Good"]
    expected_rate = (good["top3"].sum() + 20 * base) / (len(good) + 20)
    assert abs(float(known["jockey_r"]) - expected_rate) < 1e-9
    assert abs(float(debut["jockey_r"]) - base) < 1e-9
    assert scored["watch_pairs"][0]["a"] == 2 and scored["watch_pairs"][0]["b"] == 6
    payload = scores_to_json([scored], "ST")
    assert payload["model"] == "libby-horsejai-logistic-top3"
    assert payload["venue"] == "ST"
    assert payload["races"][0]["runners"][0]["p_top3"] > 0

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "tp4.html"
        path.write_text(
            "<html><body><p>第四班 1200米</p>初步貼士指數 賽日貼士指數 "
            "1 測試馬 120 蔡約翰 潘頓 3 5.5 2 另一馬 118 告東尼 周俊樂 1 8.2 完</body></html>",
            encoding="utf-8",
        )
        runners, dist, cls = parse_tipster_html(path)
        assert dist == 1200 and cls == 4 and len(runners) == 2
        assert runners[0]["name"] == "測試馬" and runners[0]["jockey"] == "潘頓"
        assert runners[0]["trainer"] == "蔡約翰" and runners[0]["odds"] == 5.5
        empty = Path(directory) / "empty.html"
        empty.write_text("<html>1200米 第四班 冇排位</html>", encoding="utf-8")
        try:
            parse_tipster_html(empty)
        except ValueError as exc:
            assert "排位" in str(exc)
        else:
            raise AssertionError("tip page without runners should fail")


def check_cli(raw):
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        hist_path = folder / "hist.csv"
        card_path = folder / "card.json"
        export_path = folder / "nested" / "regression.json"
        tips = folder / "tips"
        tips.mkdir()
        raw.to_csv(hist_path, index=False)
        reloaded = load_hist(hist_path)
        assert list(reloaded.columns)[:4] == ["date", "venue", "race", "no"]
        card = {
            "model": "libby-horsejai-card",
            "venue": "ST",
            "races": [
                {
                    "race": 4,
                    "dist": 1400,
                    "cls": 0,
                    "runners": [
                        {
                            "no": i,
                            "name": f"馬{i:02d}",
                            "jockey": "Good",
                            "trainer": "T1",
                            "draw": i,
                            "wt": 120,
                            "odds": 3 + i,
                        }
                        for i in range(1, 9)
                    ],
                }
            ],
        }
        card_path.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
        (tips / "tp4.html").write_text(
            "<html>第四班 1200米 初步貼士指數 賽日貼士指數 "
            "1 測試馬 120 蔡約翰 潘頓 3 5.5 2 另一馬 118 告東尼 周俊樂 1 8.2 完</html>",
            encoding="utf-8",
        )
        columns = _run(["--columns"])
        assert columns.returncode == 0, columns.stderr
        for name, _text in HIST_COLUMNS:
            assert name in columns.stdout
        missing = _run(["--hist", str(folder / "missing.csv")])
        assert missing.returncode == 1 and "搵唔到" in missing.stderr
        scored = _run(
            [
                "--hist",
                str(hist_path),
                "--card",
                str(card_path),
                "--export",
                str(export_path),
                "--sims",
                "200",
                "--venue",
                "HV",
            ]
        )
        assert scored.returncode == 0, scored.stderr
        assert "logloss" in scored.stdout and "AUC" in scored.stdout
        assert "coef" in scored.stdout and "== R4" in scored.stdout
        assert "cls0" in scored.stdout
        written = json.loads(export_path.read_text(encoding="utf-8"))
        assert written["model"] == "libby-horsejai-logistic-top3"
        assert written["venue"] == "ST"
        assert written["races"][0]["hv"] == 0
        assert len(written["races"][0]["runners"]) == 8
        tips_run = _run(
            ["--hist", str(hist_path), "--tips-dir", str(tips), "--tips-from", "4", "--tips-to", "4", "--sims", "50"]
        )
        assert tips_run.returncode == 0, tips_run.stderr
        assert "== R4" in tips_run.stdout and "1200m" in tips_run.stdout and "cls4" in tips_run.stdout


def _run(args):
    return subprocess.run(
        [sys.executable, "-m", "regression", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def main() -> int:
    raw, dates = synthetic_hist()
    prepared = prepare_history(raw)
    check_history_rules(raw, dates, prepared)
    check_place_codes()
    check_matches_reference(raw, prepared)
    check_card_and_tips(prepared)
    check_cli(raw)
    print("sanity check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
