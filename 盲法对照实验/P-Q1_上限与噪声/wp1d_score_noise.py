#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP1 1d 噪声带：v20.2 基线 K=5 重复（PREREG_WP1d_Arm0）的评分与 MDE 计算。

输入：bundles/wp1_bundle_k{1..5}/runs/（各 86 案 runs JSON）
输出：wp1d_noise_band.json + 打印摘要
口径：canonical_scorer 唯一；主指标=86 案宏平均 F1（主穴）；分层单诊56/复诊30。
MDE = 2·sd（N3）。逐案"稳定对/稳定错/摇摆"：5 次案级 F1 全部≥0.7=稳定对；
全部≤0.3=稳定错；其余=摇摆。
"""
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
sys.path.insert(0, BENCH)
from canonical_scorer import normalize_units, per_case_metrics  # noqa: E402

gold = pickle.load(open(os.path.join(BENCH, "_gold_results93v2.pkl"), "rb"))
SC = [c for c in gold["case_ids"] if len(gold["results"][c]["gold_members"]) > 0]
GOLD = {c: set(normalize_units(gold["results"][c]["gold_members"])) for c in SC}
# 分层同 A-1 口径：链内=PN_followup_rule 患者分组全部成员（锚案+复诊=30 案）；单诊=其余 56 案
_rule = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                       "PN_followup_rule.json"), encoding="utf-8"))
_CHAINIDS = set()
for _ids in _rule["患者分组(仅多案组)"].values():
    _CHAINIDS |= set(_ids)
REVISIT = [c for c in SC if c in _CHAINIDS]
SINGLE = [c for c in SC if c not in _CHAINIDS]
assert len(SINGLE) + len(REVISIT) == 86, (len(SINGLE), len(REVISIT))
assert len(REVISIT) == 30, len(REVISIT)


def score_runs(runs_dir):
    per = {}
    missing, skipped = [], []
    for c in SC:
        p = os.path.join(runs_dir, "%s.json" % c)
        if not os.path.exists(p):
            missing.append(c)
            continue
        d = json.load(io.open(p, encoding="utf-8"))
        if str(d.get("status", "OK")).upper() != "OK" or not d.get("主穴"):
            skipped.append(c)
            continue
        per[c] = per_case_metrics(GOLD[c], set(normalize_units(d["主穴"])))
    return per, missing, skipped


def macro(per, ids):
    vals = [per[c]["f1"] for c in ids if c in per]
    return (round(statistics.mean(vals), 4) if vals else None, len(vals))


batches = {}
for k in range(1, 6):
    rd = os.path.join(HERE, "bundles", "wp1_bundle_k%d" % k, "runs")
    per, missing, skipped = score_runs(rd)
    m_all, n_all = macro(per, SC)
    m_s, _n_s = macro(per, SINGLE)
    m_r, _n_r = macro(per, REVISIT)
    batches[k] = {"per_case": {c: per[c]["f1"] for c in per},
                  "macro86": m_all, "n_scored": n_all,
                  "macro_single56": m_s, "n_single": _n_s,
                  "macro_revisit30": m_r, "n_revisit": _n_r,
                  "missing": missing, "skipped": skipped}
    print("k%d: scored=%d/86 skipped=%s macro86=%s single=%s revisit=%s"
          % (k, n_all, skipped, m_all, m_s, m_r))

vals = [batches[k]["macro86"] for k in batches if batches[k]["n_scored"] == 86]
out = {"batch_margins": batches, "complete_batches": len(vals)}
if len(vals) >= 2:
    out["mean"] = round(statistics.mean(vals), 4)
    out["sd_sample"] = round(statistics.stdev(vals), 4) if len(vals) >= 2 else None
    out["sd_population"] = round(statistics.pstdev(vals), 4)
    out["MDE_2sd_sample"] = round(2 * statistics.stdev(vals), 4) if len(vals) >= 2 else None
    out["min"], out["max"] = min(vals), max(vals)
    # 逐案稳定性
    stable_right = stable_wrong = swing = 0
    per_case_var = {}
    for c in SC:
        cs = [batches[k]["per_case"][c] for k in batches if c in batches[k]["per_case"]]
        if len(cs) < len(vals):
            continue
        per_case_var[c] = round(statistics.pvariance(cs), 4)
        if all(v >= 0.7 for v in cs):
            stable_right += 1
        elif all(v <= 0.3 for v in cs):
            stable_wrong += 1
        else:
            swing += 1
    out["case_stability"] = {"stable_right_>=0.7": stable_right,
                              "stable_wrong_<=0.3": stable_wrong,
                              "swing": swing, "n": len(per_case_var)}
    out["per_case_variance"] = per_case_var
json.dump(out, io.open(os.path.join(HERE, "wp1d_noise_band.json"), "w",
                       encoding="utf-8", newline="\n"), ensure_ascii=False, indent=2)
if "MDE_2sd_sample" in out:
    print("mean=%s sd(sample)=%s MDE=2sd=%s min=%s max=%s stability=%s"
          % (out["mean"], out["sd_sample"], out["MDE_2sd_sample"],
             out["min"], out["max"], out["case_stability"]))
else:
    print("完成批不足 2，MDE 待批完成后计算；已登记逐批数字")
