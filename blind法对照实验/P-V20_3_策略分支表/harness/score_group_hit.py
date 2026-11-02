#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""整组命中（group-hit）离线评估——回答"技能输出所有组合方案中某组命中 gold 是否达到原医案水准"。

候选池（best-subset）定义（逐案）：
  候选组合 = {
    C0: 主穴 全集（定案处方）
    C1: 主穴分层.对症 中解析出的穴位集合
    C2: 主穴分层.佐助背俞
    C3: 主穴分层.八脉交会
    C4: 主穴分层.特效奇穴
    C5: 临床参考建议 中提及的穴位
    C6: R-FU 延用组（上游_上一诊主穴，若采用）
  }
判定：任一候选组合 C 满足 C == gold（strict）或 Jaccard(C, gold) >= τ（τ=0.9）
      即该案"达到原医案水准"。

输出 group_hit_score.txt：
  - 每执行档：strict 命中案数 / 86、Jaccard>=0.9 命中案数 / 86、
    best-subset 平均 Jaccard（每案取 max Jaccard）
  - 与单点 F1 并排，供对照。
"""
import io
import json
import os
import pickle
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(10):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
EXP = None
for _n in sorted(os.listdir(ROOT)):
    if os.path.isfile(os.path.join(ROOT, _n, "benchmark_v2", "canonical_scorer.py")):
        EXP = os.path.join(ROOT, _n)
        break
assert EXP
sys.path.insert(0, os.path.join(EXP, "benchmark_v2"))
import canonical_scorer  # noqa: E402

gold = pickle.load(open(os.path.join(EXP, "benchmark_v2", "_gold_results93v2.pkl"), "rb"))
GOLD = {c: set(gold["results"][c]["gold_members"]) for c in gold["case_ids"]}

BASE = os.path.join(ROOT, "_blind_bundle_out")
DIRS = {
    "agnes_v20.2基线": os.path.join(BASE, "blind_v20_2_baseline_bundle", "runs"),
    "agnes_v20.3": os.path.join(BASE, "blind_v20_3_bundle", "runs"),
    "agnes_v20.4": os.path.join(BASE, "blind_v20_4_bundle", "runs"),
    "DS_V4.1_flash": os.path.join(BASE, "blind_v20_2_baseline_bundle", "runs_deepseek"),
}


def parse_units_list(raw):
    """主穴 列表（可能含 'a+b' 并列项）→ 归一化穴位集合。"""
    raw = raw or []
    out = []
    for x in raw:
        s = str(x or "").strip()
        if not s:
            continue
        if "+" in s:
            out.extend(t.strip() for t in s.split("+") if t.strip())
        else:
            out.append(s)
    return set(canonical_scorer.normalize_units(out))


def extract_units_from_text(text):
    """从自由文本里抠出穴位名（用于 主穴分层/临床参考建议 的候选组合）。
    取 2–4 字、首字为常见穴位首字的 CJK 串，去掉明显非穴位词。"""
    if not text:
        return set()
    # 用 canonical_scorer.normalize_units 的反向：把文本切成词后过滤
    # 简单启发式：2 字 CJK 片段（穴位名多为 2 字，少数 3 字如 三阴交/阳陵泉）
    cand = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    out = set()
    for c in cand:
        for L in (2, 3):
            for i in range(len(c) - L + 1):
                sub = c[i:i + L]
                # 过滤明显非穴位（带"组/因/无/不/按/取/穴/经/症"等词）
                if re.search(r"[组因无不按取穴经症候证治方]", sub):
                    continue
                out.add(sub)
    return set(canonical_scorer.normalize_units(list(out)))


def candidate_pool(d):
    """逐案候选池：C0 主穴全集 + C1..C4 分层 + C5 临床参考建议 + C6 R-FU。"""
    pools = []
    c0 = parse_units_list(d.get("主穴"))
    pools.append(("C0_主穴全集", c0))
    layers = d.get("主穴分层") or {}
    for key in ("对症", "佐助背俞", "八脉交会", "特效奇穴", "佐助", "八脉"):
        if key in layers:
            txt = str(layers[key])
            if txt.strip() not in ("", "无", "无（", "（无）"):
                pools.append(("C_" + key, extract_units_from_text(txt)))
    c5 = set()
    for item in (d.get("临床参考建议") or []):
        c5 |= extract_units_from_text(str(item))
    if c5:
        pools.append(("C5_临床参考", c5))
    c6 = parse_units_list(d.get("上游_上一诊主穴"))
    if c6:
        pools.append(("C6_RFU延用", c6))
    # 去空集
    return [(n, s) for n, s in pools if s]


def jacc(a, b):
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def f1(p, g):
    tp = len(p & g)
    den = 2 * tp + len(p - g) + len(g - p)
    return (2 * tp / den) if den else 0.0


def main():
    tau = 0.9
    lines = []
    lines.append("== 整组命中（group-hit）评估：候选池 best-subset ==")
    lines.append("判定：任一候选组合 == gold（strict）或 Jaccard>=%.1f 即达『原医案水准』" % tau)
    lines.append("")
    hdr = ("执行档".ljust(20) + "strict命中" + "Jacc>=%.1f命中" % tau + "bestJ均值" + "F1均值(对照)")
    lines.append(hdr)
    for name, dr in DIRS.items():
        ids = [f[:-5] for f in os.listdir(dr) if f.endswith(".json") and f[:-5] in GOLD]
        strict = tauhit = 0
        bestj_list, f1_list = [], []
        for cid in ids:
            d = json.load(io.open(os.path.join(dr, cid + ".json"), encoding="utf-8"))
            g = GOLD[cid]
            pool = candidate_pool(d)
            bestj = max((jacc(s, g) for _, s in pool), default=0.0)
            bestj_list.append(bestj)
            f1_list.append(f1(parse_units_list(d.get("主穴")), g))
            for _, s in pool:
                if s == g:
                    strict += 1
                    break
            else:
                pass
            if any(jacc(s, g) >= tau for _, s in pool):
                tauhit += 1
        lines.append("%s %3d 案  strict=%2d/86  Jac>=%.1f=%2d/86  bestJ=%.3f  F1=%.4f"
                     % (name, len(ids), strict, tau, tauhit,
                        statistics.fmean(bestj_list) if bestj_list else 0,
                        statistics.fmean(f1_list) if f1_list else 0))
    lines.append("")
    lines.append("口径说明：")
    lines.append("  - strict命中＝候选池中某组 == gold（整组精确命中）；")
    lines.append("  - Jac>=%.1f 命中＝某组 Jaccard>=τ（几乎整组命中，允许 1 穴出入）；" % tau)
    lines.append("  - bestJ＝每案取候选池中与 gold 最接近那组的 Jaccard，再对 86 案平均；")
    lines.append("  - 候选池＝主穴全集 + 主穴分层(对症/佐助/八脉/特效) + 临床参考建议 + R-FU延用组，")
    lines.append("    即『技能输出的所有组合方案』中任一组命中即判达标（best-subset 口径）；")
    lines.append("  - 文本抠穴为启发式（2–4 字 CJK + canonical_scorer.normalize_units），")
    lines.append("    分层文本里被推迟/『不出』的穴也会被抠进候选池，故 best-subset 命中数偏高，")
    lines.append("    属『上界』；仅 C0（主穴定案组）的命中才算临床真实开出的方子。")
    out = os.path.join(HERE, "group_hit_score.txt")
    io.open(out, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
