"""自動測試：涵蓋主要功能和例外情況，印出每個案例通過或失敗。

version: 1.0
editor: Chun-Hsiang Chiang
date: 2026-12-04

    py test_cases.py

讀 data/ 裡的假資料，輸出寫到系統暫存資料夾，不改任何專案資料。
結果另存成 test_result.txt。
"""

import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
EDGE = DATA / "edge"
CONFIG = BASE / "config" / "course.json"


def run(script, *args):
    """執行一支程式，回傳 (結束代碼, 畫面輸出)。"""
    env_args = [sys.executable, "-X", "utf8", str(BASE / script), *map(str, args)]
    r = subprocess.run(env_args, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def cli(cmd, src, out, config=CONFIG):
    return run("main.py", cmd, "--config", config, "--input", src, "--out", out)


def read(path):
    return pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")


def score(out):
    for line in (out / "指標.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("總扣分"):
            return float(line.rsplit("：", 1)[1])
    raise AssertionError("找不到總扣分")


def t01_group(tmp):
    code, text = cli("group", DATA / "course_sample.csv", tmp)
    assert code == 0, text
    src, roster = read(DATA / "course_sample.csv"), read(tmp / "分組名單.csv")
    assert sorted(roster["編號"]) == sorted(src["編號"]), "有人漏掉或重複"
    sizes = Counter(roster["組別"])
    assert all(3 <= n <= 6 for n in sizes.values()), sizes
    return f"{len(roster)} 人分 {len(sizes)} 組，總扣分 {score(tmp)}"


def t02_team(tmp):
    code, text = cli("group", DATA / "course_sample.csv", tmp)
    assert code == 0, text
    roster = read(tmp / "分組名單.csv")
    teams = roster[roster["團報編號"] != ""].groupby("團報編號")["組別"].nunique()
    assert (teams == 1).all(), "團報被拆開"
    return f"{len(teams)} 團全部同組"


def t03_noteam(tmp):
    code, text = cli("group", DATA / "course_noteam.csv", tmp)
    assert code == 0, text
    return f"沒有團報欄也完成分組，總扣分 {score(tmp)}"


def t04_cp950(tmp):
    code, text = cli("group", EDGE / "course_cp950.csv", tmp)
    assert code == 0, text
    return "cp950 編碼讀取成功"


def t05_missing(tmp):
    code, text = cli("group", EDGE / "course_missing_column.csv", tmp)
    assert code != 0 and "缺少欄位：系級" in text, text
    return "顯示缺少欄位「系級」"


def t06_big_team(tmp):
    code, text = cli("group", EDGE / "course_team_too_big.csv", tmp)
    assert code != 0 and "超過每組上限" in text, text
    return "顯示團報超過上限"


def t07_single_team(tmp):
    code, text = cli("group", EDGE / "course_single_team.csv", tmp)
    assert code == 0 and "只有 1 人" in text, text
    return "顯示警告並當散客處理"


def t08_bad_option(tmp):
    code, text = cli("group", EDGE / "course_bad_option.csv", tmp)
    assert code == 0 and "不在選項內" in text, text
    return "顯示警告並忽略該值"


def t09_dup_id(tmp):
    code, text = cli("group", EDGE / "course_dup_id.csv", tmp)
    assert code == 0, text
    total = len(read(EDGE / "course_dup_id.csv"))
    roster, skipped = read(tmp / "分組名單.csv"), read(tmp / "略過名單.csv")
    assert len(skipped) == 2 and len(roster) == total - 2, (len(roster), len(skipped))
    assert roster["編號"].is_unique and (roster["組別"] != "").all()
    return f"分組名單 {len(roster)} 人，略過名單 {len(skipped)} 列"


def t10_blank_group(tmp):
    df = read(DATA / "course_manual_sample.csv")
    n_groups = df["組別"].nunique()
    df.loc[df.index[:3], "組別"] = ""
    src = tmp / "blank.csv"
    df.to_csv(src, index=False, encoding="utf-8-sig")
    code, text = cli("evaluate", src, tmp / "out")
    assert code == 0 and "是空白" in text, text
    summary, skipped = read(tmp / "out" / "各組摘要.csv"), read(tmp / "out" / "略過名單.csv")
    assert len(summary) <= n_groups and len(skipped) == 3, (len(summary), len(skipped))
    return f"排除 3 人，評估 {len(summary)} 組"


def t11_bad_config(tmp):
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    del cfg["group_size"]["max"]
    bad = tmp / "bad.json"
    bad.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    code, text = cli("group", DATA / "course_sample.csv", tmp, config=bad)
    assert code != 0 and "缺少 max" in text and "Traceback" not in text, text
    return "顯示 group_size 缺少 max"


def t12_too_few(tmp):
    src = tmp / "two.csv"
    read(DATA / "course_sample.csv").head(2).to_csv(src, index=False, encoding="utf-8-sig")
    code, text = cli("group", src, tmp / "out")
    assert code != 0 and "無法分成" in text, text
    return "2 人時顯示無法分組"


def t13_drag_excel(tmp):
    src = tmp / "course_sample.xlsx"
    shutil.copy(DATA / "course_sample.xlsx", src)
    code, text = run("drop_group.py", src, "--no-pause")
    found = list(tmp.glob("course_sample_分組結果_*/分組結果.xlsx"))
    assert code == 0 and len(found) == 1, text
    sheets = pd.ExcelFile(found[0]).sheet_names
    assert sheets == ["分組名單", "各組摘要", "指標"], sheets
    return "輸出 Excel，含 3 個工作表"


def t14_compare(tmp):
    df = read(DATA / "course_sample.csv")
    df.insert(0, "組別", [f"第{i // 6 + 1}組" for i in range(len(df))])
    src = tmp / "by_id.csv"
    df.to_csv(src, index=False, encoding="utf-8-sig")
    assert cli("evaluate", src, tmp / "base")[0] == 0
    assert cli("group", DATA / "course_sample.csv", tmp / "prog")[0] == 0
    base, prog = score(tmp / "base"), score(tmp / "prog")
    assert prog < base, (prog, base)
    return f"程式扣分 {prog}，依編號切組 {base}"


CASES = [
    ("T01", "一般分組：每人出現一次，每組 3 到 6 人", t01_group),
    ("T02", "團報成員分在同一組", t02_team),
    ("T03", "沒有團報欄的名單", t03_noteam),
    ("T04", "cp950 編碼的 CSV", t04_cp950),
    ("T05", "缺少必要欄位", t05_missing),
    ("T06", "團報人數超過上限", t06_big_team),
    ("T07", "團報編號只有 1 人", t07_single_team),
    ("T08", "專長填了清單外的值", t08_bad_option),
    ("T09", "編號重複或空白", t09_dup_id),
    ("T10", "評估時組別空白", t10_blank_group),
    ("T11", "設定檔缺少 group_size.max", t11_bad_config),
    ("T12", "人數少於下限", t12_too_few),
    ("T13", "拖曳 Excel 檔", t13_drag_excel),
    ("T14", "程式分組扣分低於依編號切組", t14_compare),
]


def main():
    lines, passed = [], 0
    for cid, title, func in CASES:
        with tempfile.TemporaryDirectory() as d:
            try:
                detail, ok = func(Path(d)), True
            except Exception as err:  # 任何錯誤都算失敗，繼續跑下一個
                detail, ok = f"{type(err).__name__}: {str(err)[:200]}", False
        passed += ok
        lines.append(f"{cid} {'通過' if ok else '失敗'}  {title}：{detail}")
        print(lines[-1])
    lines.append(f"通過 {passed} / {len(CASES)}")
    print(lines[-1])
    (BASE / "test_result.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
