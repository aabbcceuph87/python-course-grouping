"""產生測試用假資料。全部是隨機產生，不含任何真實個人資料。

version: 2.2
editor: Chun-Hsiang Chiang
date: 2026-11-22

    python gen_fake.py
    python gen_fake.py --n 120 --team-ratio 0.4 --seed 7

產出（都在 data/）：
    course_sample.csv / .xlsx   課程名單 60 人，含「團報編號」欄
    course_noteam.csv           課程名單，沒有團報欄，測試舊格式
    course_manual_sample.csv    課程人工分組範例，刻意拆開 2 到 3 團，給 evaluate 用
    edge/                       邊界測試檔：團太大、單人團、缺欄位、cp950、不在選項內、重複與空白編號

每次執行都會先清空 data/（包含裡面的子資料夾），再產生新檔案。不要把自己的報名表放在 data/。

團報成員的設計：課程的團同系級。團的成員在名單裡相鄰，貼近真實報名。
"""

import argparse
import json
import math
import random
import shutil
import sys
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
CONFIG = BASE / "config"
TEAM_COL = "團報編號"


def read_options(name):
    cfg = json.loads((CONFIG / f"{name}.json").read_text(encoding="utf-8"))
    return cfg["options"]["專長"]


def pick_skills(rng, options, k_range=(1, 2)):
    return rng.sample(options, rng.randint(*k_range))


def pick_lacking(rng, options, own):
    return rng.sample([o for o in options if o not in own], 1)


def team_sizes(rng, n, ratio, lo, hi):
    """依團報人數比例，隨機排出每團人數（每團 lo 到 hi 人）。"""
    left = round(n * ratio)
    sizes = []
    while left >= lo:
        s = rng.randint(lo, min(hi, left))
        sizes.append(s)
        left -= s
    for i in range(len(sizes)):  # 剩下不足一團的人，併入還沒滿的團，沒有就當散客
        if left == 0:
            break
        if sizes[i] < hi:
            sizes[i] += 1
            left -= 1
    return sizes


def assemble(rng, team_units, single_units, id_prefix, code_prefix):
    """團維持相鄰，團和散客的順序打散，再依序編號。"""
    units = [(u, True) for u in team_units] + [(u, False) for u in single_units]
    rng.shuffle(units)
    rows, k, i = [], 0, 0
    for members, is_team in units:
        code = ""
        if is_team:
            k += 1
            code = f"{code_prefix}{k:02d}"
        for m in members:
            i += 1
            rows.append({"編號": f"{id_prefix}{i:03d}", **m, TEAM_COL: code})
    return pd.DataFrame(rows)


def course(rng, n, ratio):
    opts = read_options("course")
    depts = ["工海一", "工海二", "電機二", "資工三", "經濟二", "外文一", "化工二", "土木三"]

    def person(dept=None):
        own = pick_skills(rng, opts)
        return {
            "性別": rng.choices(["男", "女"], weights=[60, 40])[0],
            "系級": dept or rng.choice(depts),
            "專長": "、".join(own),
            "希望找到的人": "、".join(pick_lacking(rng, opts, own)),
        }

    teams = []
    for size in team_sizes(rng, n, ratio, 2, 4):
        dept = rng.choice(depts)
        teams.append([person(dept if rng.random() < 0.85 else None) for _ in range(size)])
    singles = [[person()] for _ in range(n - sum(len(t) for t in teams))]
    return assemble(rng, teams, singles, "S", "G")


def manual_groups(rng, df, size_max=6, n_split=3):
    """模擬人工分組：依報名順序整團放進各組，再刻意拆開幾團。回傳每人的組別標籤。"""
    n = len(df)
    k = math.ceil(n / size_max)
    base, extra = divmod(n, k)
    cap = [base + 1] * extra + [base] * (k - extra)
    codes = list(df[TEAM_COL].fillna(""))

    units = []
    for idx, code in enumerate(codes):
        if code and units and units[-1][0] == code:
            units[-1][1].append(idx)
        else:
            units.append([code, [idx]])

    group, used = [None] * n, [0] * k
    for _, idxs in units:
        g = next((j for j in range(k) if used[j] + len(idxs) <= cap[j]), None)
        for ix in idxs:  # 整團放得下就放同一組，放不下才分開放
            target = g if g is not None else next(j for j in range(k) if used[j] < cap[j])
            group[ix] = target
            used[target] += 1

    team_codes = [c for c in dict.fromkeys(codes) if c]
    for code in rng.sample(team_codes, min(n_split, len(team_codes))):
        member = rng.choice([i for i in range(n) if codes[i] == code])
        others = [i for i in range(n) if not codes[i] and group[i] != group[member]]
        if others:  # 團員和別組的一位散客對調，各組人數不變
            s = rng.choice(others)
            group[member], group[s] = group[s], group[member]
    return [f"第{g + 1}組" for g in group]


def clear_data():
    """產生前先清空 data/，只留 data 資料夾本身。回傳刪除的項目數。"""
    DATA.mkdir(exist_ok=True)
    removed = 0
    for item in DATA.iterdir():
        try:
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
        except OSError as err:
            sys.exit(f"錯誤：無法刪除 {item.name}（{err.strerror}）。檔案如果正在 Excel 開著，請先關閉再執行")
        removed += 1
    return removed


def save_edge(course_df):
    d = DATA / "edge"
    d.mkdir(parents=True, exist_ok=True)

    def save(name, frame, enc="utf-8-sig"):
        frame.to_csv(d / name, index=False, encoding=enc)

    big = course_df.copy()
    big[TEAM_COL] = ""
    big.loc[big.index[:12], TEAM_COL] = "BIG"
    save("course_team_too_big.csv", big)  # 一團 12 人，超過上限 6

    one = course_df.copy()
    one[TEAM_COL] = ""
    one.loc[one.index[0], TEAM_COL] = "TYPO"
    save("course_single_team.csv", one)  # 只有 1 人的團報編號

    save("course_missing_column.csv", course_df.drop(columns=["系級"]))  # 缺欄位

    save("course_cp950.csv", course_df, enc="cp950")  # Excel 另存的常見編碼

    bad = course_df.copy()
    bad.loc[bad.index[0], "專長"] = "魔術、攝影"
    save("course_bad_option.csv", bad)  # 有不在選項清單內的值

    dup = course_df.copy()
    dup.loc[dup.index[1], "編號"] = dup.loc[dup.index[0], "編號"]
    dup.loc[dup.index[2], "編號"] = ""
    save("course_dup_id.csv", dup)  # 重複編號與空白編號


def save_pair(df, stem):
    df.to_csv(DATA / f"{stem}.csv", index=False, encoding="utf-8-sig")
    try:
        df.to_excel(DATA / f"{stem}.xlsx", index=False)
    except ImportError:
        print(f"沒有 openpyxl，略過 {stem}.xlsx（pip install openpyxl 後再跑一次）")


def main():
    ap = argparse.ArgumentParser(description="產生分組工具的測試用假資料")
    ap.add_argument("--n", type=int, default=None, help="人數，不填就是 60 人")
    ap.add_argument("--team-ratio", type=float, default=0.3, help="團報人數佔全體的比例，預設 0.3")
    ap.add_argument("--seed", type=int, default=2026, help="隨機種子，同一個種子結果固定")
    a = ap.parse_args()
    if not 0 <= a.team_ratio <= 1:
        sys.exit("錯誤：--team-ratio 要在 0 到 1 之間")
    if a.n is not None and a.n < 10:
        sys.exit("錯誤：--n 至少 10")

    rng = random.Random(a.seed)
    removed = clear_data()
    if removed:
        print(f"已清空 data/（刪除 {removed} 個項目）")

    course_df = course(rng, a.n or 60, a.team_ratio)

    save_pair(course_df, "course_sample")
    course_df.drop(columns=[TEAM_COL]).to_csv(DATA / "course_noteam.csv", index=False, encoding="utf-8-sig")

    manual = course_df.copy()
    manual.insert(0, "組別", manual_groups(rng, course_df))
    manual.to_csv(DATA / "course_manual_sample.csv", index=False, encoding="utf-8-sig")

    save_edge(course_df)

    teams = course_df[TEAM_COL].replace("", pd.NA).dropna()
    print(f"課程：{len(course_df)} 人，{teams.nunique()} 團共 {len(teams)} 人，散客 {len(course_df) - len(teams)} 人")
    print("假資料已產生在 data/，邊界測試檔在 data/edge/")


if __name__ == "__main__":
    main()
