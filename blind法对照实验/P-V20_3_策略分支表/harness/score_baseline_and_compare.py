#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""v20.2 基线盲法评分 + 与 v20.3 批同档对照。

输出：
  blind_v20_2_baseline_score.txt   —— 基线批全量评分（同 v20.3 评分器口径）
  v20_2_vs_v20_3_same_model.txt   —— 两批逐案对照 + ΔF1 归因表

用法：
  python score_baseline_and_compare.py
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
assert len(GOLD) == 93
rule = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                      "PN_followup_rule.json"), encoding="utf-8"))
FU = {g: set(ids) for g, ids in rule["患者分组(仅多案组)"].items()}

BASE = os.path.join(ROOT, "_blind_bundle_out")
B = os.path.join(BASE, "blind_v20_2_baseline_bundle", "runs")
T = os.path.join(BASE, "blind_v20_3_bundle", "runs")


def load(dir, fname):
    p = os.path.join(dir, fname)
    if not os.path.exists(p):
        raise SystemExit("缺 %s" % p)
    return json.load(io.open(p, encoding="utf-8"))


def f1(pred, g):
    p, g = set(pred), set(g)
    tp = len(p & g)
    return (2 * tp / (2 * tp + len(p - g) + len(g - p))) if (2 * tp + len(p - g) + len(g - p)) else 0.0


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
           if f.endswith(".json") and not f.startswith("_")
           and f[:-5] in GOLD]
    per = {}
    for cid in sorted(ids, key=lambda x: int(x.split("_")[1])):
        d = load(runs_dir, cid + ".json")
        per[cid] = f1(parse_pred(d.get("主穴")), GOLD[cid])
    return per, len(ids)


per_b, n_b = score_dir(B)
per_t, n_t = score_dir(T)
assert n_b == 86 and n_t == 86, (n_b, n_t)
assert set(per_b) == set(per_t), "两批案集不一致"

# 泄漏/独立性（基线批）
leak_hit, gold_exact = 0, 0
for cid in per_b:
    d = load(B, cid + ".json")
    pp = sorted(parse_pred(d.get("主穴")))
    if pp == sorted(GOLD[cid]):
        gold_exact += 1
    if pp == sorted(load(T, "leak_ref_" + cid + ".json").get("_", pp)) if False else False:
        pass  # placeholder
# 与历史 as-run 泄漏探测
G_REF = os.path.join(EXP, "sf10_阶段M5", "G_验收", "盲法v14r5", "_blind93v14r5_results.json")
if os.path.exists(G_REF):
    ref = json.load(io.open(G_REF, encoding="utf-8"))
    rmap = {}
    for k, v in ref.items():
        ck = str(k).replace("case_", "")
        try:
            rmap[ck] = [str(x) for x in (v.get("主穴") or v.get("prediction") or [])]
        except AttributeError:
            rmap[ck] = [str(x) for x in (v or [])]
    leak = 0
    for cid in per_b:
        if sorted(parse_pred(load(B, cid + ".json").get("主穴"))) == sorted(rmap.get(cid, [])):
            leak += 1
else:
    rmap, leak = {}, -1

# 分层
single = {c for c in per_b if not any(c in s for s in FU.values())}
fu = {c for c in per_b if any(c in s for s in FU.values())}
f1_mean = lambda s: statistics.fmean(per_b[c] for c in s)

# 逐案 Δ
common = sorted(set(per_b) & set(per_t), key=lambda x: int(x.split("_")[1]))
delta = {c: per_t[c] - per_b[c] for c in common}
improved = [c for c in common if delta[c] > 1e-9]
regressed = [c for c in common if delta[c] < -1e-9]
flat = [c for c in common if abs(delta[c]) <= 1e-9]

lines = []
lines.append("== v20.2 基线批（agnes-3.0-flash，omp --no-session，86/86）==")
lines.append("F1(86 案宏平均) = %.4f" % f1_mean(common))
lines.append("单诊 n=%d F1=%.4f；复诊 n=%d F1=%.4f" %
             (len(single), f1_mean(single), len(fu), f1_mean(fu)))
lines.append("与 gold 全同 = %d/86；历史 v14r5 as-run 泄漏 = %d/86（%s）" %
             (gold_exact, leak, "N/A（参照文件缺失）" if leak < 0 else ("未触发 50% 阈值" if leak / 86 < 0.5 else "⚠ 触发")))
lines.append("")
lines.append("== 同档对照：v20.2 基线批 vs v20.3 批（均 agnes-3.0-flash，同 86 案同分片）==")
lines.append("ΔF1（86 案宏平均，v20.3 − v20.2 基线）= %+.4f" %
             (f1_mean(common) and (statistics.fmean(per_t[c] for c in common) - f1_mean(common))))
lines.append("单诊层 Δ = %+.4f；复诊层 Δ = %+.4f" %
             ((statistics.fmean(per_t[c] for c in single) - f1_mean(single)),
              (statistics.fmean(per_t[c] for c in fu) - f1_mean(fu))))
lines.append("逐案：v20.3 胜 %d 案 / v20.2 胜 %d 案 / 平 %d 案" %
             (len(improved), len(regressed), len(flat)))
lines.append("")
lines.append("-- 逐案 Δ（v20.3 F1 / 基线 F1 / Δ，按 |Δ| 降序，仅列 Δ≠0）--")
for c in sorted(common, key=lambda x: -abs(delta[x])):
    if abs(delta[c]) > 1e-9:
        lines.append("%-8s  v203=%.4f  base=%.4f  Δ=%+.4f%s" %
                     (c, per_t[c], per_b[c], delta[c],
                      "  ↑改善" if delta[c] > 0 else "  ↓退步"))
lines.append("")
lines.append("== 口径登记 ==")
lines.append("两批同模型档（agnes-3.0-flash）同 prompt 契约（v20.3 批多一个『分支选择』登记字段，不入 F1）；")
lines.append("唯一差异 = 技能条文含/不含 12 条策略分支判据。ΔF1 可直接归因于分支表本身。")
lines.append("§33：本对照不得作为回调规则再测同批的依据；结论仅登记。")

out1 = os.path.join(HERE, "blind_v20_2_baseline_score.txt")
out2 = os.path.join(HERE, "v20_2_vs_v20_3_same_model.txt")
io.open(out1, "w", encoding="utf-8", newline="\n").write(
    "\n".join(lines[:6]) +
    "\n\n-- 逐案 F1（基线批，升序）--\n" +
    "\n".join("%-8s F1=%.4f" % (c, per_b[c])
              for c in sorted(common, key=lambda x: (per_b[x], x))) + "\n")
io.open(out2, "w", encoding="utf-8", newline="\n").write("\n".join(lines[5:]) + "\n")
sys.stdout.buffer.write(("\n".join(lines[:14]) + "\n").encode("utf-8"))
