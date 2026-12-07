#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP4 各臂聚合评分（纯代码层，0 次新 LLM 调用；canonical 唯一口径）。

- Arm-0：WP1d 的 5 个 batch 单次执行（各取 batch k 的 runs）
- Arm-V：5 次独立执行 → voting.py 票数≥3 归一化点级入选；复诊案上游＝voted(上一案)
  整组并入（R-FU 语义，继承部分不参与本案投票；见 P-Q4 报告 ruling 登记）
- Arm-C / Arm-CV：runs_armcv_k{1..5}（候选注入 5 遍；CV＝其投票聚合）
输出：P-Q4_架构干预/arm_scores.json（逐案 + 宏平均 + 分层 + 越界/幻觉统计）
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
sys.path.insert(0, os.path.join(ROOT, "nhx-engine", "src"))
from canonical_scorer import normalize_units, per_case_metrics  # noqa: E402
from nhx.voting import vote  # noqa: E402

gold = pickle.load(open(os.path.join(BENCH, "_gold_results93v2.pkl"), "rb"))
SC = [c for c in gold["case_ids"] if len(gold["results"][c]["gold_members"]) > 0]
GOLD = {c: set(normalize_units(gold["results"][c]["gold_members"])) for c in SC}
rule = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                      "PN_followup_rule.json"), encoding="utf-8"))
_PG = rule["患者分组(仅多案组)"]
CHAINIDS, PREV = set(), {}
for g, ids in _PG.items():
    ids2 = sorted(ids, key=lambda x: (int(x.split("_")[1]), x))
    CHAINIDS |= set(ids2)
    for i, c in enumerate(ids2):
        PREV[c] = ids2[i - 1] if i else None
REVISIT = [c for c in SC if c in CHAINIDS]
SINGLE = [c for c in SC if c not in CHAINIDS]


def load_run_dir(runs_dir):
    out = {}
    for c in SC:
        p = os.path.join(runs_dir, "%s.json" % c)
        if not os.path.exists(p):
            continue
        d = json.load(io.open(p, encoding="utf-8"))
        if str(d.get("status", "OK")).upper() != "OK" or not d.get("主穴"):
            continue
        out[c] = d
    return out


def points_of(d):
    """主穴 → 归一化点集（canonical 展开透刺/组穴/复合）。"""
    return set(normalize_units(d.get("主穴") or []))


def score(pred_map):
    """pred_map: case -> 点集 或 case -> raw run dict（自动归一化）。"""
    per = {}
    for c in SC:
        if c not in pred_map:
            continue
        v = pred_map[c]
        pts = points_of(v) if isinstance(v, dict) else set(v)
        per[c] = per_case_metrics(GOLD[c], pts)

    def macro(ids):
        vals = [per[c]["f1"] for c in ids if c in per]
        return round(statistics.mean(vals), 4) if vals else None

    return {"macro86": macro(SC), "n": len(per),
            "single56": macro(SINGLE), "revisit30": macro(REVISIT),
            "per_case": {c: round(per[c]["f1"], 4) for c in per}}


def arm_v_pred(runs_k):
    """5 次独立执行 → 点级投票 ≥3；复诊案并入 voted(上一案)（R-FU）。"""
    runs = [load_run_dir(os.path.join(P1, "wp1_bundle_k%d/runs" % k))
            for k in range(1, 6)]
    voted = {}
    for c in SC:
        sets = [points_of(runs[k][c]) for k in range(5) if c in runs[k]]
        if len(sets) < 2:
            continue
        r = vote(sets, 3, len(sets))
        voted[c] = set(r.accepted)
    pred = {}
    for c in SC:
        if c not in voted:
            continue
        p = set(voted[c])
        prev = PREV.get(c)
        if prev and prev in voted:
            p |= voted[prev]  # R-FU 整组继承（上游=voted 上一案；见报告 ruling）
        pred[c] = p
    return pred


P1 = os.path.join(ROOT, "盲法对照实验", "P-Q1_上限与噪声", "bundles")


def main():
    out = {}
    # Arm-0 各 batch 单次
    for k in range(1, 6):
        rd = os.path.join(P1, "wp1_bundle_k%d" % k, "runs")
        if os.path.isdir(rd):
            out["arm0_k%d" % k] = score(load_run_dir(rd))
    # Arm-V
    vpred = arm_v_pred(None)
    out["arm_v"] = score(vpred)
    # Arm-C / Arm-CV（若 runs_armcv 存在）
    for k in range(1, 6):
        rd = os.path.join(HERE, "runs_armcv_k%d" % k)
        if os.path.isdir(rd):
            out["arm_c_k%d" % k] = score(load_run_dir(rd))
    # Arm-C 聚合（PREREG_WP4_ArmC §2 单遍口径：k1..k5 为 5 遍独立执行；
    # 单遍代表=k1（唯一 n=86 完整遍）；均值=5 遍 batch-macro 平均，同 arm0_mean 口径）
    c_means = [out["arm_c_k%d" % k] for k in range(1, 6) if "arm_c_k%d" % k in out]
    if c_means:
        m = lambda key: round(statistics.mean([v[key] for v in c_means if v.get(key) is not None]), 4)
        out["arm_c"] = {"macro86": m("macro86"),
                        "single56": m("single56"),
                        "revisit30": m("revisit30"),
                        "n": round(statistics.mean([v["n"] for v in c_means]), 1),
                        "note": "Arm-C 5 遍 batch-macro 均值；k1 为 n=86 完整单遍代表"}
    cv_runs = []
    for k in range(1, 6):
        rd = os.path.join(HERE, "runs_armcv_k%d" % k)
        if os.path.isdir(rd):
            m = load_run_dir(rd)
            if m:
                cv_runs.append(m)
    if len(cv_runs) >= 2:
        vcv = {}
        for c in SC:
            sets = [points_of(m[c]) for m in cv_runs if c in m]
            if len(sets) >= 2:
                r = vote(sets, 3, len(sets))
                vcv[c] = set(r.accepted)
        # R-FU 同 Arm-V
        for c in SC:
            prev = PREV.get(c)
            if c in vcv and prev and prev in vcv:
                vcv[c] |= vcv[prev]
        out["arm_cv"] = score(vcv)
# 越界/幻觉（Arm-C runs 内 候选越界 字段；双口径并报，PREREG_WP4_ArmC §3）
    # 严口径=清单外穴点/主穴点总数；PREREG 口径=清单外且无 L\d+ 行号依据的穴点
    # （机械判：「主穴分层+推理要点」文本内穴名 80 字窗口内无 L\d+ 依据）
    over_total = out_pts_total = over_no_line = 0
    for k in range(1, 6):
        rd = os.path.join(HERE, "runs_armcv_k%d" % k)
        if not os.path.isdir(rd):
            continue
        for c in SC:
            p = os.path.join(rd, "%s.json" % c)
            if not os.path.exists(p):
                continue
            d = json.load(io.open(p, encoding="utf-8"))
            if str(d.get("status", "OK")).upper() != "OK":
                continue
            over = d.get("候选越界") or []
            over_total += len(over)
            text = " ".join(str(v) for v in (d.get("主穴分层") or {}).values())
            text += " " + str(d.get("推理要点") or "")
            for pt in over:
                if not re.search(re.escape(pt) + r".{0,80}?L\d+", text, re.S):
                    over_no_line += 1
            for u in (d.get("主穴") or []):
                out_pts_total += len([x for x in str(u).split("+") if x.strip()])
    out["arm_c_out_of_list_rate"] = (round(over_total / out_pts_total, 4)
                                      if out_pts_total else None)
    out["arm_c_out_of_list_no_line_rate"] = (round(over_no_line / out_pts_total, 4)
                                              if out_pts_total else None)
    json.dump(out, io.open(os.path.join(HERE, "arm_scores.json"), "w",
                           encoding="utf-8", newline="\n"),
              ensure_ascii=False, indent=1)
    for k, v in out.items():
        if isinstance(v, dict) and "macro86" in v:
            print("%s: 86=%s n=%s single=%s revisit=%s" %
                  (k, v["macro86"], v["n"], v["single56"], v["revisit30"]))
        else:
            print("%s: %s" % (k, v))


if __name__ == "__main__":
    main()
