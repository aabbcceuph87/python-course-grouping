# 課程分組工具

輸入報名 CSV，依設定檔的條件自動分組，輸出分組名單、各組摘要和對照指標。

## 安裝

需要 Python 3.9 以上、pandas 和 openpyxl（讀寫 Excel、跑自動測試用）。

```bash
py -m pip install pandas openpyxl
```

## 快速試跑

```bash
py gen_fake.py
py main.py group --config config/course.json --input data/course_sample.csv --out output/course
```

沒有團報欄的舊格式測試：

```bash
python main.py group --config config/course.json --input data/course_noteam.csv --out output/course_noteam
```

## 拖曳使用（不用打指令）

把報名 CSV 或 Excel 檔拖到 `拖曳分組.bat` 上，結果輸出在輸入檔旁邊，建一個「原檔名_分組結果_日期時間」資料夾。

| 項目 | 說明 |
| --- | --- |
| 設定檔 | 用 `config/course.json`，欄位對不上會用中文報錯 |
| 參數 | 組數自動計算，重跑 5 次，seed 42。要調整就改用 `main.py` 指令 |
| 輸入 CSV | 輸出 `分組名單.csv`、`各組摘要.csv`、`指標.txt` 三個檔 |
| 輸入 Excel | 讀第一個工作表，輸出一個 `分組結果.xlsx`，內有分組名單、各組摘要、指標三個工作表 |
| 多個檔 | 一次拖多個檔，逐一處理，各自一個結果資料夾 |
| 重跑 | 資料夾已存在時，名稱尾端加 `_2`、`_3`，不會蓋掉舊結果 |

CSV 從 Excel 另存時常是 cp950 編碼，程式會先試 UTF-8，不行再試 cp950。

`拖曳分組.bat` 內容全是英文，因為 Windows 的 cmd 用 cp950 讀檔，中文會亂碼。它呼叫 `drop_group.py`。

## 指令

### 自動分組

```bash
python main.py group --config config/course.json --input 報名名單.csv --out output/course
```

| 參數 | 說明 |
| --- | --- |
| `--config` | 設定檔路徑 |
| `--input` | 報名 CSV |
| `--out` | 輸出資料夾，預設 `output` |
| `--groups` | 指定組數，不填就依 `group_size.max` 自動計算 |
| `--restarts` | 重跑幾次取最好的結果，預設 5 |
| `--seed` | 隨機種子，同一個種子結果固定 |

### 評估已分好的名單

給人工分組或依學號切組的名單用，CSV 需多一欄「組別」。指標和自動分組用同一套算法，兩份結果可以直接比。

```bash
python main.py evaluate --config config/course.json --input data/course_manual_sample.csv --out output/course_manual
```

## 輸入 CSV 格式

### 課程（config/course.json）

| 編號 | 性別 | 系級 | 專長 | 希望找到的人 | 團報編號 |
| --- | --- | --- | --- | --- | --- |
| S001 | 男 | 工海二 | 程式 | 簡報 | G01 |

多選欄位用頓號、逗號或斜線分隔。不在選項清單內的值會被忽略，並在執行時顯示警告。

### 團報

CSV 的「團報編號」欄選填。同編號、已先組好的小團視為一個單位，人數 2 人以上，不超過 `group_size.max`。

| 編號 | ... | 團報編號 |
| --- | --- | --- |
| S001 | ... | G01 |
| S002 | ... | G01 |
| S003 | ... | |

| 情況 | 處理方式 |
| --- | --- |
| 編號相同 | 一定分在同一組 |
| 欄位留空 | 視為散客，由程式依規則分配 |
| 沒有這一欄 | 全部當散客，結果和舊版相同 |
| 某編號只有 1 人 | 視為散客，並顯示警告，多半是編號打錯 |
| 一團人數超過 `group_size.max` | 直接報錯並列出是哪一團，請調整上限或拆團 |

欄位名稱預設是「團報編號」，要改名就在設定檔加 `"team_column": "你的欄位名"`。

團報同系級的人會被 `spread` 規則扣分，這無法避免。`各組摘要.csv` 會多「團報」和「散客人數」兩欄，方便你人工確認。

## 假資料產生器

```bash
python gen_fake.py
python gen_fake.py --n 120 --team-ratio 0.4 --seed 7
```

| 參數 | 說明 |
| --- | --- |
| `--n` | 人數，不填就是 60 人 |
| `--team-ratio` | 團報人數佔全體的比例，預設 0.3 |
| `--seed` | 隨機種子，同一個種子結果固定，預設 2026 |

每次執行都會先清空 `data/`，包含裡面的子資料夾，再產生新檔案。自己的報名表不要放在 `data/`。

團報成員的設計：團同系級，成員在名單裡相鄰。

| 檔案 | 用途 |
| --- | --- |
| `data/course_sample.csv`、`.xlsx` | 課程名單，含「團報編號」欄 |
| `data/course_noteam.csv` | 沒有團報欄，測試舊格式 |
| `data/course_manual_sample.csv` | 人工分組範例，刻意拆開 2 到 3 團，給 `evaluate` 用 |
| `data/edge/` | 邊界測試檔，見下表 |

| `data/edge/` 檔案 | 預期結果 |
| --- | --- |
| `course_team_too_big.csv` | 報錯：BIG 團 12 人超過上限 6 |
| `course_single_team.csv` | 警告：TYPO 只有 1 人，視為散客 |
| `course_missing_column.csv` | 報錯：缺少「系級」欄 |
| `course_cp950.csv` | 正常分組，驗證 cp950 編碼 |
| `course_bad_option.csv` | 警告：不在選項內的專長被忽略 |
| `course_dup_id.csv` | 警告：重複編號與空白編號被略過，列在 `略過名單.csv` |

## 自動測試

```bash
py test_cases.py
```

結果印在畫面上，也存成 `test_result.txt`。

## 設定檔說明

### 專長選項

`options.專長` 是可以勾選的專長清單，由助教或老師決定。改這一行就好，程式不用動。

```json
"options": {
  "專長": ["程式", "簡報", "寫作", "訪談", "資料分析"]
}
```

報名表的「專長」和「希望找到的人」都從這份清單選。

### 規則類型

| type | 用途 | 例子 |
| --- | --- | --- |
| `balance` | 每組比例接近全體比例 | 性別 |
| `spread` | 同值的人分散到各組 | 系級 |
| `diversity` | 每組涵蓋越多種類越好 | 專長 |
| `complement` | 某人想找的能力，組內有別人會 | 希望找到的人 對 專長 |

`weight` 越大代表越重視這條規則。

### 人數

`group_size` 設定每組最少和最多人數。組數預設為「總人數 ÷ 最多人數」無條件進位，再平均分配。

## 輸出

| 檔案 | 內容 |
| --- | --- |
| `分組名單.csv` | 原始資料加上組別欄 |
| `各組摘要.csv` | 每組的性別、系級分布，以及需要人工確認的問題 |
| `指標.txt` | 對照指標與分組花費時間，有團報時多一行「團報被拆開的團數」 |
| `略過名單.csv` | 沒有編號、編號重複、評估時組別空白的列，有才輸出 |

`需要人工確認` 只在兩種情況出現：某系級人數超過平均分配量，或某人想找的能力組內沒人會。這些是換人有機會改善的問題。

有團報時，摘要多一欄 `團報造成（無法避免）`。同一個團報在該組的同系級人數，已經超過平均分配量時，換散客也解決不了，就移到這一欄，並註明是哪一團、佔幾人。這一欄供參考，不需要處理。

## 演算法

1. 同團報編號的人合成一個單位。先放大團，再放小團，最後放散客，每個單位放進「加入後扣分增加最少」的組。
2. 兩兩交換不同組的單位，扣分下降就保留，直到換不動。只換同人數的單位（散客換散客，團換同人數的團），所以每組人數不變。
3. 重跑數次，取總扣分最低的結果。

## 檔案結構

```text
拖曳分組.bat        拖曳入口，呼叫 drop_group.py
drop_group.py       拖曳入口主程式
config/course.json  課程設定檔
data/               測試資料（gen_fake.py 產生，全部是假資料）
data/edge/          邊界測試檔
load.py             讀取設定檔與 CSV
group.py            分組演算法
report.py           指標與輸出
main.py             執行入口
gen_fake.py         假資料產生器
test_cases.py       自動測試
```
