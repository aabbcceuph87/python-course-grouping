"""分組演算法：貪婪法排出初版，再用兩兩交換改善分數。

團報（同「團報編號」）合成一個單位，整包放進同一組，散客各自一個單位。
預排組別（同標籤的人固定同組）由助教先排好，程式只補齊其餘的人，預排的人不會被換走。

version: 1.2
editor: Chun-Hsiang Chiang
date: 2026-12-20

分數是「扣分」，越低越好。每條規則各自算扣分，再乘上 weight 加總。
"""

import math
import random
from collections import Counter


def as_set(value):
    if isinstance(value, frozenset):
        return value
    return frozenset([value]) if value else frozenset()


class Scorer:
    def __init__(self, people, cfg):
        self.rules = cfg["rules"]
        self.cfg = cfg
        n = len(people)

        # balance 規則需要全體比例
        self.props = {}
        for rule in self.rules:
            if rule["type"] == "balance":
                col = rule["column"]
                cnt = Counter(p[col] for p in people if p[col])
                total = sum(cnt.values()) or 1
                self.props[col] = {k: v / total for k, v in cnt.items()}

        # diversity 規則需要知道總共有幾種值
        self.n_values = {}
        for rule in self.rules:
            if rule["type"] == "diversity":
                col = rule["column"]
                spec = cfg["columns"][col]
                if spec["type"] == "choice":
                    self.n_values[col] = len(cfg["options"][spec["options"]])
                else:
                    self.n_values[col] = len({p[col] for p in people if p[col]})

    def rule_penalty(self, rule, members):
        kind = rule["type"]

        if kind == "balance":
            # 每一類的人數跟「隊伍人數 × 全體比例」差多少
            col = rule["column"]
            cnt = Counter(p[col] for p in members if p[col])
            size = len(members)
            return sum(abs(cnt.get(c, 0) - size * share) for c, share in self.props[col].items())

        if kind == "spread":
            # 同一隊裡值相同的配對數，例如同校的兩兩組合
            col = rule["column"]
            cnt = Counter(p[col] for p in members if p[col])
            return sum(c * (c - 1) / 2 for c in cnt.values())

        if kind == "diversity":
            # 隊內出現的種類數，跟可達到的最大種類數差多少
            col = rule["column"]
            union = frozenset().union(*(as_set(p[col]) for p in members)) if members else frozenset()
            target = min(self.n_values[col], len(members))
            return max(0, target - len(union))

        if kind == "complement":
            # 某人缺的能力，隊上其他人有沒有人會
            need, have = rule["need"], rule["have"]
            haves = [as_set(p[have]) for p in members]
            penalty = 0
            for i, p in enumerate(members):
                others = frozenset().union(*(h for j, h in enumerate(haves) if j != i)) if len(members) > 1 else frozenset()
                penalty += len(as_set(p[need]) - others)
            return penalty

        raise ValueError(kind)

    def group_cost(self, members):
        return sum(r.get("weight", 1) * self.rule_penalty(r, members) for r in self.rules)


def plan_sizes(n, size_min, size_max, num_groups=None):
    k = num_groups or math.ceil(n / size_max)
    if k <= 0 or n < k * size_min or n > k * size_max:
        raise ValueError(
            f"{n} 人無法分成 {k} 組且每組 {size_min} 到 {size_max} 人，請調整 group_size 或組數"
        )
    base, extra = divmod(n, k)
    return [base + 1] * extra + [base] * (k - extra)


def build_units(people):
    """團報編號相同的人合成一個單位，沒有編號的散客各自一個單位。"""
    teams = {}
    singles = []
    for p in people:
        code = p.get("_team", "")
        if code:
            teams.setdefault(code, []).append(p)
        else:
            singles.append([p])
    return list(teams.values()) + singles


def check_team_sizes(units, size_max):
    too_big = [(u[0]["_team"], len(u)) for u in units if len(u) > size_max]
    if too_big:
        detail = "、".join(f"{c}（{n}人）" for c, n in too_big)
        raise ValueError(f"團報人數超過每組上限 {size_max} 人：{detail}。請調整 group_size.max 或拆團")


def unit_lock(unit):
    """單位的預排組別標籤，沒有就回傳空字串。同一團報的人預排在不同組會報錯。"""
    labels = {p["_lock"] for p in unit if p.get("_lock")}
    if len(labels) > 1:
        code = unit[0].get("_team", "")
        raise ValueError(
            f"團報 {code} 的成員預排在不同組（{'、'.join(sorted(labels))}），"
            "請改成同一個預排組別，或把團報拆開"
        )
    return next(iter(labels)) if labels else ""


def _flat(units):
    return [p for u in units for p in u]


def _greedy(free, locked_groups, sizes, size_min, size_max, scorer, rng):
    """預排的人先放好，再放大團、小團，最後放散客。放不進去就回傳 None。"""
    multi = [u for u in free if len(u) > 1]
    singles = [u for u in free if len(u) == 1]
    rng.shuffle(multi)
    rng.shuffle(singles)
    multi.sort(key=len, reverse=True)  # 穩定排序，同人數的團維持隨機順序

    groups = [list(g) for g in locked_groups] + [[] for _ in range(len(sizes) - len(locked_groups))]
    counts = [len(_flat(g)) for g in groups]

    def place(unit, limits):
        best_key, best_g = None, None
        for g, g_units in enumerate(groups):
            if counts[g] + len(unit) > limits[g]:
                continue
            members = _flat(g_units)
            delta = scorer.group_cost(members + unit) - scorer.group_cost(members)
            key = (delta, counts[g])
            if best_key is None or key < best_key:
                best_key, best_g = key, g
        return best_g

    caps = [size_max] * len(sizes)
    for u in multi + singles:
        g = place(u, sizes)
        if g is None:
            g = place(u, caps)  # 平均人數放不下時，放寬到每組上限
        if g is None:
            return None
        groups[g].append(u)
        counts[g] += len(u)

    if any(c < size_min for c in counts):
        return None
    return groups


def _improve(groups, scorer, fixed_ids=frozenset(), max_rounds=30):
    """兩組之間交換「同人數」的單位：散客換散客，團換同人數的團。每組人數不變。預排的單位不換。"""
    costs = [scorer.group_cost(_flat(g)) for g in groups]
    for _ in range(max_rounds):
        improved = False
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                for i in range(len(groups[a])):
                    for j in range(len(groups[b])):
                        ua, ub = groups[a][i], groups[b][j]
                        if len(ua) != len(ub) or id(ua) in fixed_ids or id(ub) in fixed_ids:
                            continue
                        ga, gb = groups[a][:], groups[b][:]
                        ga[i], gb[j] = ub, ua
                        ca, cb = scorer.group_cost(_flat(ga)), scorer.group_cost(_flat(gb))
                        if ca + cb < costs[a] + costs[b] - 1e-9:
                            groups[a], groups[b] = ga, gb
                            costs[a], costs[b] = ca, cb
                            improved = True
        if not improved:
            break
    return groups, sum(costs)


def make_groups(people, cfg, num_groups=None, restarts=5, seed=42):
    """回傳 (分組結果 list[list[person]], 總扣分)。

    沒指定組數時，從「人數 ÷ 每組上限」算起，放不下就多分一組再試，直到每組不低於下限。
    """
    size = cfg["group_size"]
    units = build_units(people)
    check_team_sizes(units, size["max"])

    # 預排：同標籤的單位固定在同一組，人數多的標籤排在前面
    lock_map, free = {}, []
    for u in units:
        label = unit_lock(u)
        if label:
            lock_map.setdefault(label, []).append(u)
        else:
            free.append(u)
    labels = sorted(lock_map, key=lambda k: (-len(_flat(lock_map[k])), k))
    for label in labels:
        n_lock = len(_flat(lock_map[label]))
        if n_lock > size["max"]:
            raise ValueError(f"預排組別 {label} 有 {n_lock} 人，超過每組上限 {size['max']} 人")
    locked_groups = [lock_map[k] for k in labels]
    fixed_ids = {id(u) for g in locked_groups for u in g}

    n = len(people)
    if num_groups:
        if len(labels) > num_groups:
            raise ValueError(f"預排組別有 {len(labels)} 種，但只分 {num_groups} 組")
        candidates = [num_groups]
    else:
        start = max(math.ceil(n / size["max"]), len(labels), 1)
        candidates = list(range(start, n // size["min"] + 1))
        if not candidates:
            plan_sizes(n, size["min"], size["max"])  # 人數太少，丟出原本的說明
            raise ValueError(f"預排組別有 {len(labels)} 種，每組至少 {size['min']} 人，{n} 人放不下")

    scorer = Scorer(people, cfg)
    best_groups, best_cost = None, math.inf
    for k in candidates:
        try:
            sizes = plan_sizes(n, size["min"], size["max"], k)
        except ValueError:
            if num_groups:
                raise
            continue
        for r in range(restarts):
            rng = random.Random(seed + r)
            groups = _greedy(free, locked_groups, sizes, size["min"], size["max"], scorer, rng)
            if groups is None:
                continue
            groups, cost = _improve(groups, scorer, fixed_ids)
            if cost < best_cost:
                best_groups, best_cost = groups, cost
        if best_groups is not None:
            break  # 用最少的組數成功就停
    if best_groups is None:
        raise ValueError(
            "團報或預排組別的人數組合放不進任何組數，請調整 group_size，"
            "或檢查團報與預排組別的人數"
        )
    return [_flat(g) for g in best_groups], best_cost
