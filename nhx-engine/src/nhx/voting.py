"""WP4 自一致投票层（Arm-V / Arm-CV，PREREG_WP4_ArmV §3 冻结参数）。

K 次独立执行 → 穴位得票 ≥ 阈值入选（阈值预注册、禁止调参，N4）。
复诊层沿用既有 R-FU 语义：上游主穴整组直接继承（与 v18 条文一致），
不参与投票（继承＝确定性规则，非采样结果）。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable


@dataclass
class VoteResult:
    accepted: list[str]          # 得票≥阈值的穴位（按票数降序、穴名定序）
    rejected: list[str]          # 其余出现过的穴位
    votes: dict[str, int]        # 全量票表（含 0<票<阈值）
    k: int


def vote(points_by_run: Iterable[Iterable[str]], threshold: int,
         k: int) -> VoteResult:
    """对 K 次独立执行的主穴集合做多数投票。

    points_by_run: 每次执行的穴位序列（可含复合单元，调用方先展开为点集）
    threshold: 入选票数（PREREG 冻结，如 K=5 时 3）
    排序：票数降序 → 穴名（确定性，无随机）。
    """
    runs = [list(p) for p in points_by_run]
    if k != len(runs):
        raise ValueError("k 与输入运行数不符：%d != %d" % (k, len(runs)))
    if threshold < 1:
        raise ValueError("threshold 必须 ≥1")
    c: Counter[str] = Counter()
    for run in runs:
        for p in set(run):
            c[p] += 1
    accepted = sorted((p for p, v in c.items() if v >= threshold),
                      key=lambda x: (-c[x], x))
    rejected = sorted((p for p, v in c.items() if v < threshold),
                      key=lambda x: (-c[x], x))
    return VoteResult(accepted=accepted, rejected=rejected,
                      votes=dict(c), k=k)


def inherit_upstream(upstream_points: Iterable[str] | None,
                     voted_accepted: list[str]) -> list[str]:
    """R-FU 继承（v18 语义）：上游主穴整组并入，去重、顺序=上游优先。"""
    out: list[str] = []
    seen: set[str] = set()
    for p in list(upstream_points or []) + voted_accepted:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out
