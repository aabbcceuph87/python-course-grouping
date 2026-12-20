"""拖曳入口：把報名 CSV 或 Excel 拖到「拖曳分組.bat」（或這支程式）上，結果輸出在輸入檔旁邊。

version: 1.4
editor: Chun-Hsiang Chiang
date: 2026-12-20

做法：
    1. 看檔案欄位，用 config 資料夾裡的課程設定檔（course.json），欄位對不上會用中文報錯。
    2. 用預設參數分組：組數自動計算，重跑 5 次，seed 42。
    3. 在輸入檔旁邊建「原檔名_分組結果_日期時間」資料夾。
       輸入是 CSV，輸出名單、摘要、指標三個檔。輸入是 Excel，輸出一個 分組結果.xlsx（三個工作表）。
       有列被略過時，多一個「略過名單」檔或工作表。
    4. 一次拖多個檔，就逐一處理。

要調整組數或重跑次數，請改用 main.py 的命令列。
"""

import re
import shutil
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import pandas as pd  # noqa: E402
from openpyxl.styles import Alignment  # noqa: E402

from group import make_groups  # noqa: E402
from load import load_config, load_people, read_table  # noqa: E402
from main import team_info  # noqa: E402
from report import write_outputs  # noqa: E402

CONFIG_DIR = BASE / "config"
SUPPORTED = {".csv", ".xlsx", ".xlsm"}
MAX_COL_WIDTH = 60


def detect_config(path):
    """依欄位找出唯一符合的設定檔，回傳 (設定檔路徑, 設定)。"""
    cols = {str(c).strip() for c in read_table(path).columns}
    matched, notes = [], []
    for cfg_path in sorted(CONFIG_DIR.glob("*.json")):
        try:
            cfg = load_config(cfg_path)
        except (ValueError, KeyError) as err:
            notes.append(f"設定檔 {cfg_path.name} 有誤（{err}）")
            continue
        need = [cfg["id_column"]] + list(cfg["columns"])
        missing = [c for c in need if c not in cols]
        name = cfg.get("name", cfg_path.stem)
        if missing:
            notes.append(f"{name}缺少「{'、'.join(missing)}」")
        else:
            matched.append((cfg_path, cfg))
    if len(matched) == 1:
        return matched[0]
    if not matched:
        raise ValueError("欄位對不上任何設定檔。" + "，".join(notes))
    names = "、".join(p.name for p, _ in matched)
    raise ValueError(f"欄位同時符合多份設定檔（{names}），請改用 main.py 指定 --config")


def unique_dir(parent, name):
    out = parent / name
    n = 2
    while out.exists():
        out = parent / f"{name}_{n}"
        n += 1
    return out


def _width(text):
    return sum(2 if ord(ch) > 255 else 1 for ch in str(text))


def _to_number(value):
    """純數字的文字轉成數字，Excel 才不會在儲存格角落標綠色三角形。開頭是 0 的保留文字。"""
    text = str(value)
    if re.fullmatch(r"-?\d+", text) and (text in ("0", "-0") or not text.lstrip("-").startswith("0")):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text) and not text.lstrip("-").startswith("0") or re.fullmatch(r"-?0\.\d+", text):
        return float(text)
    return value


def build_xlsx(tmp_dir, dest):
    """把 write_outputs 產生的檔案合成一個 Excel，每個檔一個工作表。"""
    tmp = Path(tmp_dir)
    sheets = {
        "分組名單": pd.read_csv(tmp / "分組名單.csv", dtype=str, encoding="utf-8-sig").fillna(""),
        "各組摘要": pd.read_csv(tmp / "各組摘要.csv", dtype=str, encoding="utf-8-sig").fillna(""),
    }
    rows = []
    for line in (tmp / "指標.txt").read_text(encoding="utf-8").splitlines():
        if "：" in line:
            k, v = line.rsplit("：", 1)  # 指標名稱本身有「：」，所以從最後一個切
            rows.append({"項目": k, "數值": v})
    sheets["指標"] = pd.DataFrame(rows)
    for name in ("各組摘要", "指標"):  # 編號欄不轉，只轉人數、扣分、指標這類統計數字
        sheets[name] = sheets[name].astype(object).apply(lambda col: col.map(_to_number))
    if (tmp / "略過名單.csv").exists():
        sheets["略過名單"] = pd.read_csv(tmp / "略過名單.csv", dtype=str, encoding="utf-8-sig").fillna("")

    with pd.ExcelWriter(dest, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
            ws = writer.sheets[name]
            ws.freeze_panes = "A2"
            for col in ws.columns:
                longest = max((_width(c.value) for c in col if c.value is not None), default=8)
                width = min(longest + 2, MAX_COL_WIDTH)
                ws.column_dimensions[col[0].column_letter].width = width
                if longest + 2 > MAX_COL_WIDTH:  # 太長的欄位自動換行，文字才不會被切掉
                    for c in col:
                        c.alignment = Alignment(wrap_text=True, vertical="top")


def run_one(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"找不到檔案：{path}")
    if path.suffix.lower() not in SUPPORTED:
        raise ValueError("只支援 .csv 和 .xlsx 檔")

    if "組別" in {str(c).strip() for c in read_table(path).columns}:
        raise ValueError(
            "這份名單已經有「組別」欄，看起來是分好的名單。"
            "要評估它，請用 main.py 的 evaluate 指令；要重新自動分組，請先刪掉「組別」欄再拖曳"
        )
    cfg_path, cfg = detect_config(path)
    print(f"設定檔：{cfg_path.name}（{cfg.get('name', '')}）")
    raw, people, warnings, skipped = load_people(path, cfg)
    for w in warnings:
        print("警告：" + w)

    start = time.perf_counter()
    groups, _ = make_groups(people, cfg)
    elapsed = time.perf_counter() - start

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = unique_dir(path.parent, f"{path.stem}_分組結果_{stamp}")
    info = {"人數": len(people), "組數": len(groups), "分組花費時間": f"{elapsed:.2f} 秒"}
    if team_info(people):
        info["團報"] = team_info(people)

    if path.suffix.lower() == ".csv":
        summary, m = write_outputs(groups, cfg, people, raw, out_dir, info, skipped)
        result = out_dir
    else:
        tmp = tempfile.mkdtemp()
        try:
            summary, m = write_outputs(groups, cfg, people, raw, tmp, info, skipped)
            out_dir.mkdir(parents=True)
            result = out_dir / "分組結果.xlsx"
            build_xlsx(tmp, result)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    print(f"{len(people)} 人分成 {len(groups)} 組，花費 {elapsed:.2f} 秒")
    if team_info(people):
        print("團報：" + team_info(people))
    print()
    for k, v in m.items():
        print(f"{k}：{v}")
    problems = summary[summary["需要人工確認"] != ""]
    if len(problems):
        print("\n需要人工確認：")
        for _, r in problems.iterrows():
            print(f"  {r['組別']}：{r['需要人工確認']}")
    if "團報造成（無法避免）" in summary.columns:
        forced = summary[summary["團報造成（無法避免）"] != ""]
        if len(forced):
            print("\n團報造成，無法避免（參考即可）：")
            for _, r in forced.iterrows():
                print(f"  {r['組別']}：{r['團報造成（無法避免）']}")
    if len(skipped):
        print(f"\n有 {len(skipped)} 列沒有進分組，請看「略過名單」")
    print(f"\n結果已存到：{result}")


def pause():
    print("\n按任意鍵關閉視窗...")
    try:
        import msvcrt
        msvcrt.getch()
    except ImportError:
        try:
            input()
        except EOFError:
            pass


def main(argv):
    no_pause = "--no-pause" in argv
    paths = [a for a in argv if a != "--no-pause"]

    if not paths:
        print("用法：把報名 CSV 或 Excel 檔拖到「拖曳分組.bat」上。")
    for p in paths:
        print(f"\n===== {Path(p).name} =====")
        try:
            run_one(p)
        except (ValueError, FileNotFoundError, PermissionError) as err:
            print(f"錯誤：{err}")
        except Exception:
            print("發生預期外的錯誤，請把下面的內容貼給編輯者：")
            traceback.print_exc()
    if not no_pause:
        pause()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
