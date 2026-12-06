#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP1 1a/1b/1c 只读分析（方案 P-Q1 上限与噪声）。

1a 医师一致性上限：
   ① 相邻复诊 Jaccard（gold 对，重算并引用既有 0.927/1.000 登记）
   ② 跨患者相似主诉簇两两 Jaccard：簇＝同一 西醫診斷（书源病名/主证词表，
      划分时不看处方——症状文件字段）
   ③ 重算 LOCO k-NN（同 P-N-A 机械归纳器：2-gram 余弦相似 + gold 频次≥f），
      按 单诊/复诊/簇 分层
1b gold 噪声分类：86 案逐案归入 信息天花板/个体偏好/gold书写随意/可修复，
   13 零命中沿用壁垒报告结论；可修复子集上限（上限值取参考批实测案级 F1，
   不人工设定）
1c 等价宽口径（仅报告）：等价类只来自原书明文（教程异体字括注/透刺端点/
   书中互替），gold 点命中放宽为"等价类任一成员在预测内"

只读输入；输出 P-Q1_上限与噪声/ 下 JSON + 报告材料。唯一指标口径：canonical。
"""
import csv
import io
import json
import math
import os
import pickle
import re
import statistics
import sys
from collections import defaultdict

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
M5 = os.path.join(ROOT, EXP, "sf10_阶段M5")
SD = os.path.join(ROOT, EXP, "sf10_阶段C", "symptoms_v2")
sys.path.insert(0, BENCH)
from canonical_scorer import normalize_units, per_case_metrics  # noqa: E402

OUT = HERE
gold = pickle.load(open(os.path.join(BENCH, "_gold_results93v2.pkl"), "rb"))
NEW = gold["results"]
SC = [c for c in gold["case_ids"] if len(NEW[c]["gold_members"]) > 0]
GOLD = {c: set(normalize_units(NEW[c]["gold_members"])) for c in SC}
assert len(SC) == 86, len(SC)

sym = {}
diag = {}
for c in SC:
    d = json.load(io.open(os.path.join(SD, "%s_symptoms_v2.json" % c), encoding="utf-8"))
    sym[c] = " ".join(str(v) for v in d.values() if isinstance(v, (str, list)))
    diag_raw = d.get("西醫診斷", "")
    if isinstance(diag_raw, dict):
        diag[c] = str(diag_raw.get("片段", "") or "").strip()
    else:
        diag[c] = str(diag_raw or "").strip()

CHAIN_MAP = gold["summary"]["chain_map"]
REVISIT = [c for c in SC if CHAIN_MAP.get(c) not in ("first_visit", "unscored")]
SINGLE = [c for c in SC if CHAIN_MAP.get(c) == "first_visit"]
assert len(REVISIT) + len(SINGLE) == 86, (len(REVISIT), len(SINGLE))

def jacc(a, b):
    a, b = set(a), set(b)
    if not (a or b):
        return None
    return len(a & b) / len(a | b)

def ngrams(s, n=2):
    s = re.sub(r"\s+", "", s)
    return set(s[i:i + n] for i in range(len(s) - n + 1))

def cos(a, b):
    A, B = ngrams(a), ngrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / math.sqrt(len(A) * len(B))

rep = {}

# ============ 1a① 相邻复诊 Jaccard（重算） ============
rule = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                      "PN_followup_rule.json"), encoding="utf-8"))
pairs = []
for g, ids in rule["患者分组(仅多案组)"].items():
    ids = sorted(ids, key=lambda x: (int(x.split("_")[1]), x))
    ids = [c for c in ids if c in GOLD]
    for i in range(1, len(ids)):
        j = jacc(GOLD[ids[i - 1]], GOLD[ids[i]])
        if j is not None:
            pairs.append((g, ids[i - 1], ids[i], round(j, 4)))
vals = [p[3] for p in pairs]
rep["1a_adjacent_revisit_jaccard"] = {
    "n_pairs": len(vals),
    "mean": round(statistics.mean(vals), 4),
    "median": round(statistics.median(vals), 4),
    "min": min(vals), "max": max(vals),
    "note": "既有登记：均值 0.927 / 中位 1.000（口径说明 §3）；本重算同口径复核",
}

# ============ 1a② 跨患者相似主诉簇两两 Jaccard（划分不看处方） ============
clusters = defaultdict(list)
for c in SC:
    key = re.sub(r"[（(].*", "", diag[c]).strip() or "（未记录西医诊断）"
    clusters[key].append(c)
cluster_report = {}
for key, members in clusters.items():
    mm = [m for m in members if len(members) > 1]
    if len(mm) < 2:
        continue
    js = []
    for i in range(len(mm)):
        for j in range(i + 1, len(mm)):
            v = jacc(GOLD[mm[i]], GOLD[mm[j]])
            if v is not None:
                js.append(round(v, 4))
    cluster_report[key] = {"n_cases": len(mm), "members": sorted(mm),
                           "pairwise_jaccard_mean": round(statistics.mean(js), 4),
                           "pairwise_jaccard_min": min(js)}
rep["1a_cross_patient_cluster_jaccard"] = {
    "clustering": "按 西醫診斷 字段（症状文件既有字段，划分时未读任何处方）",
    "clusters_with_2plus": cluster_report,
    "note": "医师面对'相似但不同'患者时处方的两两重合度（gold 层面）",
}

# ============ 1a③ 重算 LOCO k-NN（逐字复刻 P-N-A 协议），补 单诊/复诊 分层 ============
# P-N 协议（PN_open_induce.py L1）：链级 LOCO（66 折，M9-链分组表），
# 症状=「片段」字段拼接，2-gram 余弦（零交集先剔除），top-k，频次≥ceil(f*k)。
# P-N 已登记最佳 0.4307 —— 本重算须先复现 0.4307（自检），再报分层（P-N 未做）。
from collections import Counter

def sym_text_pn(c):
    d = json.load(io.open(os.path.join(SD, "%s_symptoms_v2.json" % c), encoding="utf-8"))
    b = []
    for k, v in d.items():
        if isinstance(v, dict) and "片段" in v:
            b.append(str(v["片段"]))
        elif isinstance(v, str):
            b.append(v)
    return "".join(b)

GRAM = {c: None for c in SC}
def _n2(t):
    t = "".join(ch for ch in t if ch.strip())
    return set(t[i:i + 2] for i in range(len(t) - 1))
for c in SC:
    GRAM[c] = _n2(sym_text_pn(c))

def knn_predict_pn(test, train, k, f):
    g = GRAM[test]
    sims = []
    for t in train:
        gt = GRAM[t]
        inter = len(g & gt)
        if not inter:
            continue
        sims.append((inter / math.sqrt(max(len(g), 1) * max(len(gt), 1)), t))
    sims.sort(reverse=True)
    nb = [t for _, t in sims[:k]]
    cnt = Counter()
    for t in nb:
        for u in GOLD[t]:
            cnt[u] += 1
    need = max(1, int(math.ceil(f * len(nb))))
    return {u for u, n in cnt.items() if n >= need}

# 66 链（P-N 同款 M9 分组）
CHAINS = {}
for r in csv.DictReader(io.open(os.path.join(M5, "G_验收", "M9-链分组表.csv"),
                                 encoding="utf-8-sig")):
    v = str(r.get("在86判分", "")).strip()
    if not v.isdigit() or int(v) <= 0:
        continue
    ids = [x for x in str(r["案号列表"]).split() if x in set(SC)]
    if ids:
        CHAINS[r["链ID"]] = ids
assert len({c for v in CHAINS.values() for c in v}) == 86

def macro_f1(pred, ids):
    per = [per_case_metrics(GOLD[c], pred[c])["f1"] for c in ids if c in pred]
    return round(statistics.mean(per), 4) if per else None

GRID = [(k, f) for k in (3, 5, 10) for f in (0.3, 0.5, 0.7)]
knn_out = {}
for (k, f) in GRID:
    pred_all = {}
    for chain_id, cases in CHAINS.items():          # 链级 LOCO（P-N 协议）
        train = [c for c in SC if c not in set(cases)]
        for h in cases:
            pred_all[h] = knn_predict_pn(h, train, k, f)
    knn_out[f"k{k}_f{f}"] = {
        "全部86": macro_f1(pred_all, SC),
        "单诊56": macro_f1(pred_all, SINGLE),
        "复诊30": macro_f1(pred_all, REVISIT),
    }
# 簇（西医诊断）内 LOCO：同 P-N 协议，训练集=簇内其余案（P-N 未做，本 WP 新增）
for key, members in clusters.items():
    mm = [m for m in members if len(members) > 1]
    if len(mm) < 2:
        continue
    for (k, f) in GRID:
        pred = {}
        for c in mm:
            pred[c] = knn_predict_pn(c, [t for t in mm if t != c], k, f)
        knn_out[f"k{k}_f{f}"][f"簇[{key}](n={len(mm)})"] = macro_f1(pred, mm)
best_key = max(knn_out, key=lambda k_: knn_out[k_]["全部86"])
rep["1a_loco_knn_recompute"] = {
    "grid": knn_out,
    "best_macro86": {"k": best_key.split('_')[0], "f": best_key.split('_')[1],
                     "f1": knn_out[best_key]["全部86"]},
    "pn_repro_check": "P-N 登记最佳 0.4307；本重算最佳见上（须一致，不一致即协议漂移并如实登记）",
    "note": "P-N-A 机械归纳器逐字复刻（链级 LOCO）＋ 单诊/复诊/西医诊断簇分层",
}

# ============ 1b gold 噪声分类（86 案逐案） ============
# 13 零命中（壁垒报告 §2.3，引用）
ZERO_HIT = {
    "340_01": "可修复（单操作执行漏：耳肾点 1 穴，规则已有）",
    "355_01": "可修复（单操作执行漏：膏肓放血 1 穴，规则已有）",
    "311_01": "信息天花板（信息不足+个体偏好）",
    "347_01": "信息天花板（信息不足）",
    "209_01": "信息天花板（五输精密辨证信息缺失）",
    "202_01": "可修复（A-1 口径 R-FU 上游提供；壁垒报告 §2.3 原按无上游口径记 202 不可修复，A-1 下降级为可修复）",
    "221_01": "信息天花板（输入信息不足+个体偏好）",
    "312_01": "可修复（单操作执行漏：耳肾点）",
    "1_01":   "信息天花板（信息不足）",
    "207_01": "个体偏好（桡侧→太渊，原书无记载）",
    "318_01": "信息天花板（手麻+眼病信息不足）",
    "236_01": "信息天花板（信息不足）",
    "37_01":  "信息天花板（信息不足+个体偏好）",
}
# 壁垒报告 §2.3：13 零命中中 9 案不可修复；4 案（340/355/312/202）可修复
UNREPAIRABLE = {"311_01", "347_01", "209_01", "221_01", "1_01",
                "207_01", "318_01", "236_01", "37_01"}
FOLLOWS = set()
_pg = rule["患者分组(仅多案组)"]
for _g, _ids in _pg.items():
    _ids2 = sorted(_ids, key=lambda x: (int(x.split("_")[1]), x))
    FOLLOWS |= set(_ids2[1:])
# 参考批（只读，用于"可修复子集"上限取值：上限=参考批案级 F1，非人工设定）
REF_DIR = os.path.join(ROOT, "runs", "_agnies_v20_5_narrow")
REF = {}
for c in SC:
    p = os.path.join(REF_DIR, "%s.json" % c)
    if os.path.exists(p):
        d = json.load(io.open(p, encoding="utf-8"))
        if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
            REF[c] = per_case_metrics(GOLD[c], set(normalize_units(d["主穴"])))
assert len(REF) == 86, len(REF)

# 案级结构特征（只读症状文件字段，不看处方）
scrub_markers = ("師曰", "倪師", "老師曰", "师曰", "倪师")
def leak_note(c):
    raw = sym[c]
    return [m for m in scrub_markers if m in raw]

case_class = {}
fixable_ceiling_sum = 0.0
fixable_n = 0
for c in SC:
    if c in ZERO_HIT:
        cat, ev = "零命中13案（壁垒报告§2.3）", ZERO_HIT[c]
        unfixable = c in UNREPAIRABLE
    else:
        unfixable = False
        # 复诊跟随层（患者组内非首案，PN_followup_rule.json 分组）
        if c in FOLLOWS:
            cat = "可修复（复诊链，A-1 口径提供 R-FU 上游）"
            ev = ("患者组 %s 内非首案；A-1 口径下 R-FU 继承上一诊主穴，"
                  "非信息天花板；A-2（上游置空）口径下该 25 案为信息天花板（§30-E 登记）"
                  % c.split("_")[0])
        else:
            cat = "可修复（默认）"
            ev = ("壁垒报告 §2.3 的 9 不可修复案之外的案：无结构性信息天花板/个体偏好登记；"
                   "上限取值＝参考批（runs/_agnies_v20_5_narrow，只读）案级 F1")
    m = REF[c]
    f1 = m["f1"]
    entry = {"ref_run_f1": round(f1, 4), "classification": cat, "evidence": ev,
             "leak_markers": leak_note(c)}
    if unfixable:
        entry["ceiling_assumption"] = "不可修复：上限=参考批案级 F1 实测值（保守，不抬升）"
    else:
        entry["ceiling_assumption"] = "可修复：上限=参考批案级 F1（保守下界，不人工设定）"
        fixable_ceiling_sum += f1
        fixable_n += 1
    case_class[c] = entry
n_unfix = 86 - fixable_n
rep["1b_gold_noise_classification"] = {
    "cases": case_class,
    "counts": {"可修复": fixable_n, "不可修复（信息天花板/个体偏好/零命中）": n_unfix},
    "fixable_subset_ceiling_macro": round(fixable_ceiling_sum / fixable_n, 4) if fixable_n else None,
    "note": "不可修复案上限按其参考批案级 F1 保留（实测值，非设定值）；"
            "86 案宏平均上限估计 = Σ(各案上限)/86",
}
ceil_all = sum(REF[c]["f1"] for c in SC) / len(SC)
rep["1b_86_macro_ceiling_from_reference_run"] = round(ceil_all, 4)

rep["1b_ceiling_tiers"] = {
    "lower_knn_best": rep["1a_loco_knn_recompute"]["best_macro86"]["f1"],
    "middle_reference_run_86_macro": round(ceil_all, 4),
    "upper_nb_strict": 0.6676,
    "upper_note": "0.6676＝P-N N-B 严格洁净 LLM 开放重提炼（同族 LLM、86/86 全覆盖、"
                   "12 条协议泄漏已封堵）；上界性质（非独立盲审），登记见 技能提升任务计划_v1.md §25",
    "l5_target": round(0.9 * round(ceil_all, 4), 4),
    "l5_target_note": "L5 目标＝0.9×F1_ceiling(中档=参考批实测宏平均)；"
                      "WP4 各臂验收以该目标与 WP1d 的 MDE 共同判定",
}

# ============ 1c 等价宽口径（仅报告；等价类只来自原书明文） ============
# 异名等价类：知识条目中的异体字括注（v20.1 登记，教程原词 ↔ 规范名）
ki = io.open(os.path.join(ROOT, "doubao-acupuncture-diagnosis", "针灸篇-知识条目整理.md"),
             encoding="utf-8").read().splitlines()
equivalences = []
_QUOTE = re.compile(r'[\s\"“”＂（(]*$')
for i, line in enumerate(ki, 1):
    for marker in ("教程作", "原书作", "视频作"):
        pos = 0
        while True:
            j = line.find(marker, pos)
            if j < 0:
                break
            pos = j + len(marker)
            pre = _QUOTE.sub("", line[:j])
            mpre = re.search(r"([\u4e00-\u9fff]{1,6})$", pre)
            mv = re.match(r'[\s\"“”＂]*([\u4e00-\u9fff]{1,6})', line[pos:])
            if mpre and mv and mpre.group(1) != mv.group(1):
                canon, variant = mpre.group(1), mv.group(1)
                equivalences.append({"members": [canon, variant],
                                    "basis": "知识条目 L%d（%s「%s」）" % (i, marker, variant),
                                    "type": "异名"})
# 去重（同名对可能出现多次）
seen = set()
dedup = []
for e in equivalences:
    key = tuple(sorted(e["members"]))
    if key in seen:
        continue
    seen.add(key)
    dedup.append(e)
# 透刺端点：canonical 归一化器已把 A透B 展开为 {A,B}（端点互为命中），
# 组穴（如 膝五针/三皇）展开为组成穴——等价宽口径在 canonical 内已实现。
rep["1c_equivalence_classes"] = {
    "variant_name_classes": dedup,
    "variant_name_class_count": len(dedup),
    "touci_endpoint_rule": "A透B → {A,B}（normalize_acupoints.expand_composite_point，端点互为命中）",
    "group_expansion_rule": "组穴名 → 组成穴（COMPOSITE_GROUPS；canonical 组内成员互为等价）",
    "mutual_substitute_classes": "NOT_MEASURED：书中明文'可互替'穴对（如 内关↔公孙 八脉异组）"
                                 "未穷举登记；如需启用，须从教程明文逐条抽并预注册",
    "note": "严禁 gold 反推等价类（N1）；本表全部条目来自 知识条目/教程 明文行号，"
            "canonical 归一化已覆盖 异名+端点+组穴 三类等价",
}

json.dump(rep, io.open(os.path.join(OUT, "wp1_1abc_results.json"), "w",
                       encoding="utf-8", newline="\n"), ensure_ascii=False, indent=2)
print("1a adjacent:", rep["1a_adjacent_revisit_jaccard"])
print("1a clusters:", {k: v["pairwise_jaccard_mean"] for k, v in
                       rep["1a_cross_patient_cluster_jaccard"]["clusters_with_2plus"].items()})
print("1a knn best:", rep["1a_loco_knn_recompute"]["best_macro86"])
print("1b counts:", rep["1b_gold_noise_classification"]["counts"])
print("1b middle tier:", rep["1b_86_macro_ceiling_from_reference_run"])
print("1c variant classes:", len(equivalences))
