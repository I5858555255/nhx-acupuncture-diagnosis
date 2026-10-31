#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""v20.4（否决型）三批同档对照评分。

输出：
  blind_v20_4_score.txt        —— v20.4 批全量评分
  v20_4_vs_base_v20_3.txt     —— 三批对照（v20.2 基线 0.5780 / v20.3 0.5440 / v20.4 ?）
                                  + 逐案 Δ vs 基线
用法：
  python score_v20_4.py
"""
import io
import json
import os
import pickle
import statistics
import sys
from collections import Counter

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
rule = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                      "PN_followup_rule.json"), encoding="utf-8"))
FU = {g: set(ids) for g, ids in rule["患者分组(仅多案组)"].items()}

BASE = os.path.join(ROOT, "_blind_bundle_out")
R_B = os.path.join(BASE, "blind_v20_2_baseline_bundle", "runs")
R_T = os.path.join(BASE, "blind_v20_3_bundle", "runs")
R_V = os.path.join(BASE, "blind_v20_4_bundle", "runs")


def load(d, fname):
    p = os.path.join(d, fname)
    if not os.path.exists(p):
        raise SystemExit("缺 %s" % p)
    return json.load(io.open(p, encoding="utf-8"))


def f1(pred, g):
    p, g = set(pred), set(g)
    tp = len(p & g)
    denom = 2 * tp + len(p - g) + len(g - p)
    return (2 * tp / denom) if denom else 0.0


def parse_pred(raw):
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
    return canonical_scorer.normalize_units(out)


def score_dir(runs_dir):
    ids = [f[:-5] for f in os.listdir(runs_dir)
           if f.endswith(".json") and f[:-5] in GOLD]
    per, meta = {}, {}
    for cid in ids:
        d = load(runs_dir, cid + ".json")
        per[cid] = f1(parse_pred(d.get("主穴")), GOLD[cid])
        meta[cid] = d
    return per, meta, len(ids)


per_b, meta_b, n_b = score_dir(R_B)
per_t, meta_t, n_t = score_dir(R_T)
per_v, meta_v, n_v = score_dir(R_V)
assert n_b == 86 and n_t == 86 and n_v == 86, (n_b, n_t, n_v)

single = {c for c in per_v if not any(c in s for s in FU.values())}
fu = {c for c in per_v if any(c in s for s in FU.values())}
fmean = lambda d, s: statistics.fmean(d[c] for c in s)

# 闸门自检执行率（v20.4 新增登记，不入 F1）
gate_written = 0
for cid in per_v:
    m = json.dumps(meta_v.get("辨证", "") or "") + json.dumps(meta_v.get("推理要点", "") or "")
    if "闸门自检" in m or "无命中" in m:
        gate_written += 1

# 逐案 Δ vs 基线
common = sorted(set(per_v) & set(per_b), key=lambda x: int(x.split("_")[1]))
delta = {c: per_v[c] - per_b[c] for c in common}
win = [c for c in common if delta[c] > 1e-9]
loss = [c for c in common if delta[c] < -1e-9]
flat = [c for c in common if abs(delta[c]) <= 1e-9]

# v20.3 逐案
delta_t = {c: per_t[c] - per_b[c] for c in common}

lines = []
lines.append("== v20.4 否决型批（agnes-3.0-flash，omp --no-session，86/86）==")
lines.append("F1(86 案宏平均) = %.4f" % fmean(per_v, common))
lines.append("单诊 n=%d F1=%.4f；复诊 n=%d F1=%.4f" %
             (len(single), fmean(per_v, single), len(fu), fmean(per_v, fu)))
lines.append("闸门自检执行率：写出 %d/86（仅登记纪律，不入 F1）" % gate_written)
lines.append("")
lines.append("== 三批同档对照（agnes-3.0-flash，同 86 案同分片）==")
lines.append("批次                    F1(86)   单诊     复诊")
lines.append("v20.2 基线（无分支条文） %.4f   %.4f   %.4f" %
             (fmean(per_b, common), fmean(per_b, single), fmean(per_b, fu)))
lines.append("v20.3 命令式 12 条      %.4f   %.4f   %.4f" %
             (fmean(per_t, common), fmean(per_t, single), fmean(per_t, fu)))
lines.append("v20.4 否决型 8 道闸门    %.4f   %.4f   %.4f" %
             (fmean(per_v, common), fmean(per_v, single), fmean(per_v, fu)))
lines.append("")
lines.append("Δ vs 基线：v20.3 = %+.4f；v20.4 = %+.4f（单诊层 v20.4 = %+.4f）" %
             (fmean(per_t, common) - fmean(per_b, common),
              fmean(per_v, common) - fmean(per_b, common),
              fmean(per_v, single) - fmean(per_b, single)))
lines.append("逐案 vs 基线：v20.4 胜 %d / 基线胜 %d / 平 %d" % (len(win), len(loss), len(flat)))
lines.append("")
lines.append("-- v20.4 逐案 Δ（vs 基线；|Δ|>0.01 才列）--")
for c in sorted(common, key=lambda x: -abs(delta[x])):
    if abs(delta[c]) > 0.01:
        lines.append("%-8s  v204=%.4f  base=%.4f  Δ=%+.4f%s   (v203=%.4f)" %
                     (c, per_v[c], per_b[c], delta[c],
                      " ↑" if delta[c] > 0 else " ↓", per_t[c]))
lines.append("")
lines.append("== 口径登记 ==")
lines.append("三批同执行档（agnes-3.0-flash）同分片同契约；差异＝技能条文（无/命令式12条/否决式8闸）。")
lines.append("§33：本对照不得作为回调规则再测同批的依据；结论仅登记。")

out1 = os.path.join(HERE, "blind_v20_4_score.txt")
out2 = os.path.join(HERE, "v20_4_vs_base_v20_3.txt")
io.open(out1, "w", encoding="utf-8", newline="\n").write("\n".join(lines[:7]) +
    "\n\n-- 逐案 F1（v20.4 批，升序）--\n" +
    "\n".join("%-8s F1=%.4f" % (c, per_v[c])
              for c in sorted(common, key=lambda x: (per_v[x], x))) + "\n")
io.open(out2, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
sys.stdout.buffer.write(("\n".join(lines[:12]) + "\n").encode("utf-8"))
