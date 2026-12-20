"""執行入口。

version: 1.4
editor: Chun-Hsiang Chiang
date: 2026-12-20

分組：
    python main.py group --config config/course.json --input data/course_sample.csv --out output/course

評估一份已經分好的名單（例如往年人工分組），CSV 需有「組別」欄：
    python main.py evaluate --config config/course.json --input data/course_manual_sample.csv --out output/course_manual
"""

import argparse
import sys
import time

import pandas as pd

from group import make_groups
from load import load_config, load_people
from report import write_outputs


def print_result(summary, m):
    print()
    print(summary.to_string(index=False))
    print()
    for k, v in m.items():
        print(f"{k}：{v}")


def team_info(people):
    """團報統計，沒有團報就回傳 None。"""
    codes = {p["_team"] for p in people if p["_team"]}
    if not codes:
        return None
    in_team = sum(1 for p in people if p["_team"])
    return f"{len(codes)} 團共 {in_team} 人，散客 {len(people) - in_team} 人"


def cmd_group(args):
    cfg = load_config(args.config)
    raw, people, warnings, skipped = load_people(args.input, cfg)
    for w in warnings:
        print("警告：" + w)

    start = time.perf_counter()
    groups, _ = make_groups(people, cfg, num_groups=args.groups, restarts=args.restarts, seed=args.seed)
    elapsed = time.perf_counter() - start

    info = {"人數": len(people), "組數": len(groups), "分組花費時間": f"{elapsed:.2f} 秒"}
    if team_info(people):
        info["團報"] = team_info(people)
    summary, m = write_outputs(groups, cfg, people, raw, args.out, info, skipped)
    print(f"{len(people)} 人分成 {len(groups)} 組，花費 {elapsed:.2f} 秒")
    if len(skipped):
        print(f"有 {len(skipped)} 列沒有進分組，請看「略過名單.csv」")
    print_result(summary, m)
    print(f"\n結果已存到 {args.out}")


def cmd_evaluate(args):
    cfg = load_config(args.config)
    raw, people, warnings, skipped = load_people(args.input, cfg)
    for w in warnings:
        print("警告：" + w)

    if args.group_col not in raw.columns:
        sys.exit(f"CSV 缺少「{args.group_col}」欄，無法評估")

    id_col = cfg["id_column"]
    labels = raw[args.group_col].fillna("").astype(str).str.strip()
    gid = dict(zip(raw[id_col].astype(str).str.strip(), labels))

    # 組別留空的人不能算成一組，列出警告後排除
    blank = [p for p in people if not gid.get(p["_id"])]
    if blank:
        ids = "、".join(p["_id"] for p in blank)
        print(f"警告：{len(blank)} 人的「{args.group_col}」是空白（{ids}），已排除在評估外")
        mask = raw[id_col].astype(str).str.strip().isin([p["_id"] for p in blank])
        extra = raw[mask].fillna("")
        extra.insert(0, "列號", extra.index + 2)
        extra.insert(1, "略過原因", "組別空白")
        skipped = pd.concat([skipped, extra], ignore_index=True).fillna("")
        raw = raw[~mask]
        people = [p for p in people if gid.get(p["_id"])]
    if not people:
        raise ValueError(f"「{args.group_col}」欄全部空白，無法評估")

    order = [g for g in dict.fromkeys(g for g in labels if g) if any(gid[p["_id"]] == g for p in people)]
    groups = [[p for p in people if gid[p["_id"]] == g] for g in order]

    info = {"人數": len(people), "組數": len(groups), "來源": args.input}
    if team_info(people):
        info["團報"] = team_info(people)
    raw = raw.drop(columns=[args.group_col])
    summary, m = write_outputs(groups, cfg, people, raw, args.out, info, skipped, names=order)
    print_result(summary, m)
    print(f"\n結果已存到 {args.out}")


def main():
    parser = argparse.ArgumentParser(description="課程分組工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("group", help="依設定檔自動分組")
    g.add_argument("--config", required=True)
    g.add_argument("--input", required=True)
    g.add_argument("--out", default="output")
    g.add_argument("--groups", type=int, default=None, help="指定組數，不填就自動計算")
    g.add_argument("--restarts", type=int, default=5, help="重跑幾次取最好的結果")
    g.add_argument("--seed", type=int, default=42)
    g.set_defaults(func=cmd_group)

    e = sub.add_parser("evaluate", help="評估一份已分好的名單")
    e.add_argument("--config", required=True)
    e.add_argument("--input", required=True)
    e.add_argument("--out", default="output")
    e.add_argument("--group-col", default="組別")
    e.set_defaults(func=cmd_evaluate)

    args = parser.parse_args()
    try:
        args.func(args)
    except (ValueError, FileNotFoundError) as err:
        sys.exit(f"錯誤：{err}")


if __name__ == "__main__":
    main()
