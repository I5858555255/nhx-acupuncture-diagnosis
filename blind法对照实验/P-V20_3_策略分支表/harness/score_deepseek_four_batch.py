#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DeepSeek 官方 API（deepseek-flash 默认思考档）v20.2 基线批评分 + 四批同案对照。

对照口径：
  - 同 86 案同分片同链内保序；
  - 4 个执行档：agnes-3.0-flash（v20.2 基线批）/ agnes-3.0-flash（v20.3 批）/
    agnes-3.0-flash（v20.4 批）/ DeepSeek-V4.1-Flash（本批，默认思考档，7 条硬规则相同，
    仅 prompt 末尾追加"输出格式硬约束"段——该段不改变选穴判定，只防解析失败，登记为
    口径脚注，不影响 F1 可比性）。
输出：
  blind_deepseek_flash_score.txt
  v20_2_four_batch_same_case.txt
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
DIRS = {
    "agnes_v20.2基线": os.path.join(BASE, "blind_v20_2_baseline_bundle", "runs"),
    "agnes_v20.3": os.path.join(BASE, "blind_v20_3_bundle", "runs"),
    "agnes_v20.4": os.path.join(BASE, "blind_v20_4_bundle", "runs"),
    "DS_V4.1_flash_默认思考": os.path.join(BASE, "blind_v20_2_baseline_bundle", "runs_deepseek"),
}


def load(d, f):
    p = os.path.join(d, f)
    if not os.path.exists(p):
        raise SystemExit("缺 %s" % p)
    return json.load(io.open(p, encoding="utf-8"))


def f1(pred, g):
    p, g = set(pred), set(g)
    tp = len(p & g)
    den = 2 * tp + len(p - g) + len(g - p)
    return (2 * tp / den) if den else 0.0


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
    ids = [f[:-5] for f in os.listdir(runs_dir) if f.endswith(".json") and f[:-5] in GOLD]
    per, ok = {}, 0
    for cid in ids:
        d = load(runs_dir, cid + ".json")
        if str(d.get("status", "OK")).upper() != "OK" or not d.get("主穴"):
            continue
        ok += 1
        per[cid] = f1(parse_pred(d.get("主穴")), GOLD[cid])
    return per, ok, len(ids)


res = {}
for name, dr in DIRS.items():
    per, ok, total = score_dir(dr)
    res[name] = (per, ok, total)
    print("%s: OK %d/%d" % (name, ok, total), file=sys.stdout, flush=True)

common = set()
for per, ok, _ in res.values():
    common = set(per) if not common else common & set(per)
common = sorted(common, key=lambda x: int(x.split("_")[1]))
assert len(common) == 86, len(common)

single = {c for c in common if not any(c in s for s in FU.values())}
fu = {c for c in common if any(c in s for s in FU.values())}
fmean = lambda per, s: statistics.fmean(per[c] for c in s)

lines = []
lines.append("== 四执行档同案对照（86 案，canonical_scorer，agnes 三批 + DeepSeek V4.1-Flash 默认思考档）==")
lines.append("执行档                              F1(86)   单诊 n=56  复诊 n=30")
hdr_rows = []
for name in ("agnes_v20.2基线", "agnes_v20.3", "agnes_v20.4", "DS_V4.1_flash_默认思考"):
    per = res[name][0]
    lines.append("%-34s %.4f   %.4f     %.4f" %
                 (name, fmean(per, common), fmean(per, single), fmean(per, fu)))
lines.append("")
lines.append("Δ vs agnes 基线批：")
base_per = res["agnes_v20.2基线"][0]
for name in ("agnes_v20.3", "agnes_v20.4", "DS_V4.1_flash_默认思考"):
    per = res[name][0]
    lines.append("  %-28s ΔF1=%+.4f（单诊 %+.4f / 复诊 %+.4f）" %
                 (name, fmean(per, common) - fmean(base_per, common),
                  fmean(per, single) - fmean(base_per, single),
                  fmean(per, fu) - fmean(base_per, fu)))
lines.append("")
lines.append("== DeepSeek V4.1-Flash（默认思考档）逐案 Δ（vs agnes 基线批）==")
ds = res["DS_V4.1_flash_默认思考"][0]
deltas = []
for c in common:
    deltas.append((c, ds[c] - base_per[c]))
for c, d in sorted(deltas, key=lambda x: -abs(x[1])):
    if abs(d) > 0.01:
        lines.append("%-8s  DS=%.4f  agnes=%.4f  Δ=%+.4f%s" %
                     (c, ds[c], base_per[c], d, " ↑" if d > 0 else " ↓"))
lines.append("")
lines.append("== 口径脚注 ==")
lines.append("1. DeepSeek 批执行档=DeepSeek-V4.1-Flash-1017（官方 API，默认思考档 high，"
              "temperature=0，输出追加『输出格式硬约束』段仅防解析失败，不改变选穴判定）；")
lines.append("2. agnes 三批=agnes-3.0-flash（omp --no-session），无思考/推理参数，输出 JSON；")
lines.append("3. 两档间 ΔF1 含（模型档 + 思考档 + 提示追加）三重差异，用于回答『换执行档本身"
              "还差多少』，不用于规则回滚裁定（§33：本批不作为任何规则再调的同批依据）；")
lines.append("4. 86/86 完整性通过，SKIPPED=0；逐案 F1 全量见 blind_deepseek_flash_score.txt。")

per, ok, total = res["DS_V4.1_flash_默认思考"]
io.open(os.path.join(HERE, "blind_deepseek_flash_score.txt"), "w",
        encoding="utf-8", newline="\n").write(
    "DeepSeek V4.1-Flash（默认思考档）v20.2 基线批，86/86 OK\n"
    "\n-- 逐案 F1（升序）--\n" +
    "\n".join("%-8s F1=%.4f" % (c, per[c]) for c in sorted(common, key=lambda x: (per[x], x)))
    + "\n")
io.open(os.path.join(HERE, "v20_2_four_batch_same_case.txt"), "w",
        encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
sys.stdout.buffer.write(("\n".join(lines[:12]) + "\n").encode("utf-8"))
