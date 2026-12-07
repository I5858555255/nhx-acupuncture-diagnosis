#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP4 一次性诊断测量（PREREG_WP4_ArmC §4：候选层对 86 gold 的 recall@15，
仅定位瓶颈在"候选缺口"还是"选择阶段"；**禁止据此调整 N**）。"""
import io
import json
import os
import pickle
import statistics
import sys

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
BENCH = os.path.join(ROOT, EXP, "benchmark_v2")
SD = os.path.join(ROOT, EXP, "sf10_阶段C", "symptoms_v2")
sys.path.insert(0, BENCH)
sys.path.insert(0, os.path.join(ROOT, "nhx-engine", "src"))
from canonical_scorer import normalize_units  # noqa: E402
from nhx.candidates import build_rule_index, generate_candidates  # noqa: E402

gold = pickle.load(open(os.path.join(BENCH, "_gold_results93v2.pkl"), "rb"))
SC = [c for c in gold["case_ids"] if len(gold["results"][c]["gold_members"]) > 0]
GOLD = {c: set(normalize_units(gold["results"][c]["gold_members"])) for c in SC}
VOCAB = json.load(io.open(os.path.join(ROOT, "盲法对照实验", "P-Q2_BDRT",
                                       "_point_vocab.json"), encoding="utf-8"))
SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis")
RULES = build_rule_index(os.path.join(SKILL, "针灸篇-知识条目整理.md"),
                         os.path.join(SKILL, "references", "特效库全量.json"),
                         os.path.join(SKILL, "references", "治则手法库.json"), VOCAB)

recs = []
for c in SC:
    text = io.open(os.path.join(SD, "%s_symptoms_v2.json" % c),
                   encoding="utf-8").read()
    cs = generate_candidates(text, RULES, 15)
    top = set(cs.top_n(15))
    g = GOLD[c]
    recs.append({"case": c, "n_gold": len(g), "n_cand": len(cs.ranked),
                 "recall_at_15": round(len(g & top) / len(g), 4) if g else None})
vals = [r["recall_at_15"] for r in recs if r["recall_at_15"] is not None]
out = {"n": len(recs), "mean_recall_at_15": round(statistics.mean(vals), 4),
       "median": round(statistics.median(vals), 4),
       "cases_zero_recall": [r["case"] for r in recs if r["recall_at_15"] == 0],
       "note": "一次性诊断（非调参）：候选缺口（低 recall 案）vs 选择阶段（Arm-0 已出对但排序靠后）",
       "per_case": recs}
json.dump(out, io.open(os.path.join(HERE, "wp4_diagnostic_recall.json"), "w",
                       encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print("mean recall@15 vs 86 gold =", out["mean_recall_at_15"],
      "| zero-recall cases:", len(out["cases_zero_recall"]))
