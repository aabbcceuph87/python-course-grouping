"""分組演算法：貪婪法排出初版，再用兩兩交換改善分數。

團報（同「團報編號」）合成一個單位，整包放進同一組，散客各自一個單位。

version: 1.1
editor: Chun-Hsiang Chiang
date: 2026-11-16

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


def _flat(units):
    return [p for u in units for p in u]


def _greedy(units, sizes, size_min, size_max, scorer, rng):
    """先放大團，再放小團，最後放散客。放不進去就回傳 None。"""
    multi = [u for u in units if len(u) > 1]
    singles = [u for u in units if len(u) == 1]
    rng.shuffle(multi)
    rng.shuffle(singles)
    multi.sort(key=len, reverse=True)  # 穩定排序，同人數的團維持隨機順序

    groups = [[] for _ in sizes]
    counts = [0] * len(sizes)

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
    for u in multi:
        g = place(u, sizes)
        if g is None:
            g = place(u, caps)  # 平均人數放不下時，放寬到每組上限
        if g is None:
            return None
        groups[g].append(u)
        counts[g] += len(u)
    for u in singles:
        g = place(u, sizes)
        if g is None:
            return None
        groups[g].append(u)
        counts[g] += len(u)

    if any(c < size_min for c in counts):
        return None
    return groups


def _improve(groups, scorer, max_rounds=30):
    """兩組之間交換「同人數」的單位：散客換散客，團換同人數的團。每組人數不變。"""
    costs = [scorer.group_cost(_flat(g)) for g in groups]
    for _ in range(max_rounds):
        improved = False
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                for i in range(len(groups[a])):
                    for j in range(len(groups[b])):
                        ua, ub = groups[a][i], groups[b][j]
                        if len(ua) != len(ub):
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
    """回傳 (分組結果 list[list[person]], 總扣分)。"""
    size = cfg["group_size"]
    units = build_units(people)
    check_team_sizes(units, size["max"])
    sizes = plan_sizes(len(people), size["min"], size["max"], num_groups)
    scorer = Scorer(people, cfg)

    best_groups, best_cost = None, math.inf
    for r in range(restarts):
        rng = random.Random(seed + r)
        groups = _greedy(units, sizes, size["min"], size["max"], scorer, rng)
        if groups is None:
            continue
        groups, cost = _improve(groups, scorer)
        if cost < best_cost:
            best_groups, best_cost = groups, cost
    if best_groups is None:
        raise ValueError("團報的人數組合放不進指定的組數，或有組低於人數下限，請調整 group_size 或 --groups")
    return [_flat(g) for g in best_groups], best_cost
