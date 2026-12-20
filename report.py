"""計算對照指標，輸出分組名單與各組摘要。

version: 1.4
editor: Chun-Hsiang Chiang
date: 2026-12-20
"""

from collections import Counter
from pathlib import Path

import pandas as pd

from group import Scorer, as_set


def _fmt(value):
    if isinstance(value, frozenset):
        return "、".join(sorted(value))
    return value


def _spread_caps(groups, col):
    """每個值平均分到各組時，一組最多該有幾人。"""
    k = len(groups)
    total = Counter(p[col] for m in groups for p in m if p[col])
    return total, {v: -(-c // k) for v, c in total.items()}


def _biggest_team_share(members, col, value):
    """同一個團報在這組裡，有幾人的 col 等於 value。回傳 (團報編號, 人數)。"""
    cnt = Counter(p["_team"] for p in members if p.get("_team") and p[col] == value)
    return cnt.most_common(1)[0] if cnt else ("", 0)


def group_details(groups, cfg, scorer, names=None):
    """每組的摘要資料與問題清單。"""
    label = cfg.get("group_label", "組")
    caps = {r["column"]: _spread_caps(groups, r["column"])[1]
            for r in cfg["rules"] if r["type"] == "spread"}
    has_team = any(p.get("_team") for m in groups for p in m)
    has_lock = any(p.get("_lock") for m in groups for p in m)
    rows = []
    for gi, members in enumerate(groups, start=1):
        row = {"組別": names[gi - 1] if names else f"第{gi}{label}", "人數": len(members)}
        if has_lock:
            row["預排組別"] = "、".join(sorted({p["_lock"] for p in members if p.get("_lock")}))
        if has_team:
            codes = Counter(p["_team"] for p in members if p.get("_team"))
            row["團報"] = "、".join(f"{c}（{n}人）" for c, n in sorted(codes.items()))
            row["散客人數"] = sum(1 for p in members if not p.get("_team"))
        issues = []
        forced = []  # 團報造成、無法避免的問題
        for rule in cfg["rules"]:
            kind = rule["type"]
            if kind in ("balance", "spread"):
                col = rule["column"]
                cnt = Counter(p[col] for p in members if p[col])
                row[col] = " ".join(f"{k}{v}" for k, v in sorted(cnt.items()))
                if kind == "spread":
                    over = {k: v for k, v in cnt.items() if v > caps[col][k]}
                    fixable, unavoidable = [], []
                    for k, v in sorted(over.items()):
                        cap = caps[col][k]
                        code, share = _biggest_team_share(members, col, k)
                        if share > cap:  # 單一團報就已經超過平均分配量，換人也無法解決
                            unavoidable.append(f"{k}{v}人（平均分配最多{cap}人，其中團報{code}佔{share}人）")
                        else:
                            fixable.append(f"{k}{v}人（平均分配最多{cap}人）")
                    if fixable:
                        issues.append("同" + col + "過多：" + "、".join(fixable))
                    if unavoidable:
                        forced.append("同" + col + "過多：" + "、".join(unavoidable))
            elif kind == "diversity":
                col = rule["column"]
                union = frozenset().union(*(as_set(p[col]) for p in members))
                row[col + "種類"] = "、".join(sorted(union))
            elif kind == "complement":
                need, have = rule["need"], rule["have"]
                unmet = []
                for p in members:
                    others = frozenset().union(*(as_set(q[have]) for q in members if q is not p))
                    miss = as_set(p[need]) - others
                    if miss:
                        unmet.append(f"{p['_id']}缺{'、'.join(sorted(miss))}")
                if unmet:
                    issues.append(f"「{need}」沒人補：" + "，".join(unmet))
        row["扣分"] = round(scorer.group_cost(members), 2)
        row["需要人工確認"] = "；".join(issues) if issues else ""
        if has_team:
            row["團報造成（無法避免）"] = "；".join(forced)
        rows.append(row)
    return pd.DataFrame(rows)


def metrics(groups, cfg, people):
    """前後對照用的指標，人工分組與程式分組都用這一套算。"""
    scorer = Scorer(people, cfg)
    result = {}
    for rule in cfg["rules"]:
        kind = rule["type"]
        if kind == "balance":
            col = rule["column"]
            props = scorer.props[col]
            devs = []
            for members in groups:
                cnt = Counter(p[col] for p in members if p[col])
                size = len(members)
                devs.append(max(abs(cnt.get(c, 0) / size - s) for c, s in props.items()) * 100)
            result[f"{col}：各組比例最大偏差平均（百分點）"] = round(sum(devs) / len(devs), 1)
        elif kind == "spread":
            col = rule["column"]
            dup = 0
            for members in groups:
                cnt = Counter(p[col] for p in members if p[col])
                dup += sum(v - 1 for v in cnt.values() if v > 1)
            total, _ = _spread_caps(groups, col)
            lower = sum(max(0, c - len(groups)) for c in total.values())
            result[f"{col}：重複人數合計（理論最少 {lower}）"] = dup
        elif kind == "diversity":
            col = rule["column"]
            kinds = [len(frozenset().union(*(as_set(p[col]) for p in m))) for m in groups]
            result[f"{col}：每組平均種類數"] = round(sum(kinds) / len(kinds), 2)
        elif kind == "complement":
            need, have = rule["need"], rule["have"]
            total = unmet = 0
            for members in groups:
                for p in members:
                    others = frozenset().union(*(as_set(q[have]) for q in members if q is not p))
                    total += len(as_set(p[need]))
                    unmet += len(as_set(p[need]) - others)
            result[f"「{need}」沒人補的項目數"] = f"{unmet} / {total}"
    team_groups = {}
    for gi, members in enumerate(groups):
        for p in members:
            if p.get("_team"):
                team_groups.setdefault(p["_team"], set()).add(gi)
    if team_groups:
        split = sum(1 for s in team_groups.values() if len(s) > 1)
        result["團報被拆開的團數"] = f"{split} / {len(team_groups)}"
    result["總扣分（越低越好）"] = round(sum(scorer.group_cost(m) for m in groups), 2)
    return result


def write_outputs(groups, cfg, people, raw_df, out_dir, extra_info=None, skipped=None, names=None):
    """names：各組的顯示名稱，沒給就用「第N組」。評估已分好的名單時，傳入原本的組名。"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    label = cfg.get("group_label", "組")
    id_col = cfg["id_column"]

    # 1. 名單：原始 CSV 加上組別欄
    gname = names or [f"第{gi}{label}" for gi in range(1, len(groups) + 1)]
    gid = {p["_id"]: gname[gi] for gi, m in enumerate(groups) for p in m}
    rank = {name: gi for gi, name in enumerate(gname)}
    roster = raw_df.copy()
    roster.insert(0, "組別", roster[id_col].astype(str).str.strip().map(gid))
    roster["_order"] = roster["組別"].map(rank)
    roster = roster.sort_values(["_order", id_col]).drop(columns="_order")
    roster.to_csv(out / "分組名單.csv", index=False, encoding="utf-8-sig")

    # 2. 各組摘要
    scorer = Scorer(people, cfg)
    summary = group_details(groups, cfg, scorer, names)
    summary.to_csv(out / "各組摘要.csv", index=False, encoding="utf-8-sig")

    # 3. 略過的列：有才輸出。同一個輸出資料夾重跑且這次沒有略過，就移除舊檔
    skip_path = out / "略過名單.csv"
    if skipped is not None and len(skipped):
        skipped.to_csv(skip_path, index=False, encoding="utf-8-sig")
    elif skip_path.exists():
        skip_path.unlink()

    # 4. 指標
    m = metrics(groups, cfg, people)
    lines = [f"{cfg.get('name', '分組')} 對照指標", ""]
    for k, v in (extra_info or {}).items():
        lines.append(f"{k}：{v}")
    lines += [f"{k}：{v}" for k, v in m.items()]
    (out / "指標.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return summary, m
