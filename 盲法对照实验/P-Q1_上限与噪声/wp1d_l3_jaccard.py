#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""L3 执行稳定性（方案 §2 L3 行）：同一输入 K=5 次，主穴集合的平均两两 Jaccard。

输入：WP1d 5 batch runs（k1..k5，同案同档同协议）
输出：wp1d_l3_jaccard.json（全案/单诊/复诊 三层的平均两两 Jaccard；K=5 → 每案 C(5,2)=10 对）
"""
import io
import json
import os
import sys
from itertools import combinations

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
EXP = next(n for n in os.listdir(ROOT)
           if os.path.isfile(os.path.join(ROOT, n, "benchmark_v2", "canonical_scorer.py")))
sys.path.insert(0, os.path.join(ROOT, EXP, "benchmark_v2"))
from canonical_scorer import normalize_units  # noqa: E402
import pickle

gold = pickle.load(open(os.path.join(ROOT, EXP, "benchmark_v2",
                                     "_gold_results93v2.pkl"), "rb"))
SC = [c for c in gold["case_ids"] if len(gold["results"][c]["gold_members"]) > 0]
B = os.path.join(HERE, "bundles")

def load(k):
    out = {}
    for c in SC:
        p = os.path.join(B, "wp1_bundle_k%d" % k, "runs", "%s.json" % c)
        if not os.path.exists(p):
            continue
        d = json.load(io.open(p, encoding="utf-8"))
        if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
            out[c] = set(normalize_units(d["主穴"]))
    return out

runs = [load(k) for k in range(1, 6)]


def jac(a, b):
    u = len(a | b)
    return (len(a & b) / u) if u else None


common = [c for c in SC if all(c in r for r in runs)]
allj, per = [], {}
for c in common:
    vals = [jac(x, y) for x, y in combinations([r[c] for r in runs], 2)]
    vals = [v for v in vals if v is not None]
    if vals:
        per[c] = round(sum(vals) / len(vals), 4)
        allj.extend(vals)

# 分层（PN 患者分组：链内 30 / 单诊 56）
import json as _j
_rule = _j.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                     "PN_followup_rule.json"), encoding="utf-8"))
CH = set()
for _ids in _rule["患者分组(仅多案组)"].values():
    CH |= set(_ids)

def layer(vals):
    import statistics
    return round(statistics.mean(vals), 4) if vals else None

out = {"n_cases_full_k5": len(common),
       "mean_pairwise_jaccard_all": layer(allj),
       "mean_pairwise_jaccard_revisit30": layer([v for c, v in per.items() if c in CH]),
       "mean_pairwise_jaccard_single56": layer([v for c, v in per.items() if c not in CH]),
       "target": "≥0.85（方案 §2 L3，WP1 基线后由用户确认）",
       "per_case": per}
json.dump(out, io.open(os.path.join(HERE, "wp1d_l3_jaccard.json"), "w",
                       encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print("L3 平均两两 Jaccard（K=5）：all=%s 复诊=%s 单诊=%s（n=%d 案全 5 次 OK）"
      % (out["mean_pairwise_jaccard_all"], out["mean_pairwise_jaccard_revisit30"],
         out["mean_pairwise_jaccard_single56"], len(common)))
