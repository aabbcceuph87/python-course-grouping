"""讀取設定檔與報名 CSV，轉成程式內部用的資料格式。

version: 1.4
editor: Chun-Hsiang Chiang
date: 2026-12-20
"""

import json
import re
from pathlib import Path

import pandas as pd

RULE_TYPES = {"balance", "spread", "diversity", "complement"}
MULTI_SPLIT = re.compile(r"[,，、/;；]")
TEAM_COL = "團報編號"  # 選填欄位：同編號的人一定同組，留空就是散客
LOCK_COL = "預排組別"  # 選填欄位：同標籤的人固定同組，助教先排好，程式補齊其餘的人


def load_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)

    for key in ("id_column", "group_size", "columns", "rules"):
        if key not in cfg:
            raise ValueError(f"設定檔缺少 {key}")

    size = cfg["group_size"]
    if not isinstance(size, dict):
        raise ValueError("group_size 要寫成 {\"min\": 3, \"max\": 6} 的格式")
    for key in ("min", "max"):
        if key not in size:
            raise ValueError(f"設定檔的 group_size 缺少 {key}")
        if type(size[key]) is not int or size[key] < 1:
            raise ValueError(f"group_size 的 {key} 要是 1 以上的整數")
    if size["min"] > size["max"]:
        raise ValueError("group_size 的 min 不能大於 max")

    options = cfg.get("options", {})
    for col, spec in cfg["columns"].items():
        if spec["type"] == "choice" and spec.get("options") not in options:
            raise ValueError(f"欄位 {col} 指定的選項清單 {spec.get('options')} 不存在")

    for rule in cfg["rules"]:
        if rule["type"] not in RULE_TYPES:
            raise ValueError(f"不支援的規則類型：{rule['type']}")
        cols = [rule["need"], rule["have"]] if rule["type"] == "complement" else [rule["column"]]
        for c in cols:
            if c not in cfg["columns"]:
                raise ValueError(f"規則用到的欄位 {c} 沒有定義在 columns")
    return cfg


def _parse_cell(value, multi):
    if pd.isna(value) or str(value).strip() == "":
        return frozenset() if multi else ""
    text = str(value).strip()
    if multi:
        return frozenset(p.strip() for p in MULTI_SPLIT.split(text) if p.strip())
    return text


def read_table(path):
    """讀 CSV 或 Excel（第一個工作表），全部當文字。CSV 先試 UTF-8，不行再試 Excel 常見的 cp950。"""
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            return pd.read_excel(p, dtype=str, sheet_name=0).dropna(how="all")
        except ImportError:
            raise ValueError("讀 Excel 需要 openpyxl，請先執行：pip install openpyxl")
    for enc in ("utf-8-sig", "cp950"):
        try:
            return pd.read_csv(p, dtype=str, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV 編碼無法辨識，請另存成 UTF-8 的 CSV")


def load_people(csv_path, cfg):
    """回傳 (有效列的 DataFrame, 人員清單, 警告訊息, 略過的列)。

    沒有編號或編號重複的列不進分組，另外放進「略過的列」，附列號和原因。
    """
    df = read_table(csv_path)
    df.columns = [c.strip() for c in df.columns]

    id_col = cfg["id_column"]
    required = [id_col] + list(cfg["columns"])
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"CSV 缺少欄位：{'、'.join(missing)}")

    options = cfg.get("options", {})
    team_col = cfg.get("team_column", TEAM_COL)
    lock_col = cfg.get("lock_column", LOCK_COL)
    warnings = []
    people = []
    seen = set()
    kept, skipped = [], []  # 保留的列索引、略過的列

    for idx, row in df.iterrows():
        line = idx + 2  # 第 1 列是標題
        pid = str(row[id_col]).strip()
        if not pid or pid == "nan":
            warnings.append(f"第 {line} 列沒有編號，已略過")
            skipped.append({"列號": line, "略過原因": "沒有編號", **row.fillna("").to_dict()})
            continue
        if pid in seen:
            warnings.append(f"第 {line} 列編號 {pid} 重複，已略過")
            skipped.append({"列號": line, "略過原因": "編號重複", **row.fillna("").to_dict()})
            continue
        seen.add(pid)
        kept.append(idx)

        person = {"_id": pid}
        person["_team"] = _parse_cell(row[team_col], False) if team_col in df.columns else ""
        person["_lock"] = _parse_cell(row[lock_col], False) if lock_col in df.columns else ""
        for col, spec in cfg["columns"].items():
            multi = spec.get("multi", False)
            value = _parse_cell(row[col], multi)

            if spec["type"] == "choice":
                allowed = set(options[spec["options"]])
                values = set(value) if multi else ({value} if value else set())
                bad = values - allowed
                if bad:
                    warnings.append(
                        f"第 {line} 列（{pid}）的「{col}」有不在選項內的值："
                        f"{'、'.join(sorted(bad))}，已忽略"
                    )
                if multi:
                    value = frozenset(values & allowed)
                else:
                    value = value if value in allowed else ""
            person[col] = value
        people.append(person)

    # 只有 1 人的團報編號視為散客，多半是編號打錯
    team_cnt = {}
    for person in people:
        if person["_team"]:
            team_cnt[person["_team"]] = team_cnt.get(person["_team"], 0) + 1
    for code, n in team_cnt.items():
        if n == 1:
            warnings.append(f"團報編號 {code} 只有 1 人，視為散客，請確認編號有沒有打錯")

    return df.loc[kept], people, warnings, pd.DataFrame(skipped)
