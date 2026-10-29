#!/usr/bin/env python
# -*- coding: utf-8 -*-
# v20.3 盲法重跑评分器
"""
用法：
    python score_blind_runs.py --runs <runs目录> [--out blind_v20_3_score.txt]

与 v19 harness 评分器同构（canonical 唯一口径、86/86 完整性闸门、泄漏探测、分层），
参照基线更新为 v19 盲法 0.6104 / v19 预测级 0.5991，并新增「分支选择字段执行率」统计
（仅登记执行率，不参与 F1；v20.3 分支表本身不改变任何选穴规则的输出，只是强制选 1 条路径）。

只读：除输出 txt 外不写任何文件。
"""
import argparse
import io
import json
import os
import pickle
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# 向上找仓库根：须含 doubao-acupuncture-diagnosis
ROOT = None
_d = HERE
for _ in range(10):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT, "未定位到 nhx 仓库根（含 doubao-acupuncture-diagnosis 的目录）"
EXP = None
for _n in sorted(os.listdir(ROOT)):
    if os.path.isfile(os.path.join(ROOT, _n, "benchmark_v2", "canonical_scorer.py")):
        EXP = os.path.join(ROOT, _n)
        break
assert EXP, "未找到 benchmark_v2/canonical_scorer.py 所在实验根"
BENCH = os.path.join(EXP, "benchmark_v2")
G = os.path.join(EXP, "sf10_阶段M5", "G_验收")
sys.path.insert(0, BENCH)
from canonical_scorer import normalize_units  # noqa: E402

REF = {"v14r5": (362, 316, 331, 0.5185),
       "v18": (420, 263, 273, 0.5949),
       "v19预测级": (424, 265, 269, 0.5991),
       "v19盲法": (437, 181, 256, 0.6104)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--out", default="blind_v20_3_score.txt")
    a = ap.parse_args()

    rule = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                          "PN_followup_rule.json"), encoding="utf-8"))

    gold = pickle.load(open(os.path.join(BENCH, "_gold_results93v2.pkl"), "rb"))
    SC = [c for c in gold["case_ids"] if len(gold["results"][c]["gold_members"]) > 0]
    GOLD = {c: set(normalize_units(gold["results"][c]["gold_members"])) for c in SC}

    out = []
    out.append("== v20.3 盲法重跑评分（策略分支条件表）==")
    out.append("")

    # ---- 1) 完整性 / 合法性 ----
    missing, skipped, bad, P, SRC = [], [], [], {}, {}
    for c in SC:
        p = os.path.join(a.runs, "%s.json" % c)
        if not os.path.exists(p):
            missing.append(c)
            continue
        try:
            d = json.load(io.open(p, encoding="utf-8"))
        except Exception as e:
            bad.append("%s: JSON 解析失败 (%s)" % (c, e))
            continue
        st = str(d.get("status", "OK"))
        if st.upper() != "OK":
            skipped.append("%s: %s" % (c, d.get("reason", "")))
            continue
        pts = d.get("主穴")
        if not isinstance(pts, list) or not pts or not all(isinstance(x, str) and x.strip() for x in pts):
            bad.append("%s: 主穴 缺失/非字符串数组/为空" % c)
            continue
        if d.get("case_id") and d["case_id"] != c:
            bad.append("%s: case_id 不符 (%s)" % (c, d["case_id"]))
            continue
        P[c] = pts
        SRC[c] = p

    out.append("1) 完整性：应 %d 案 / 实到 %d 案 / 缺失 %d / SKIPPED %d / 非法 %d"
               % (len(SC), len(P), len(missing), len(skipped), len(bad)))
    for lbl, arr in (("缺失", missing), ("SKIPPED", skipped), ("非法", bad)):
        if arr:
            out.append("   [%s] %s" % (lbl, "；".join(arr[:12]) + ("…" if len(arr) > 12 else "")))
    if missing or skipped or bad or len(P) != len(SC):
        out.append("")
        out.append("2) 结果：**REJECTED** —— 不满足 86/86，按协议拒绝出 F1。")
        txt = "\n".join(out) + "\n"
        io.open(os.path.join(HERE, a.out), "w", encoding="utf-8", newline="\n").write(txt)
        sys.stdout.buffer.write(txt.encode("utf-8"))
        sys.exit(2)

    # ---- 2) 指标 ----
    tp = fp = fn = 0
    f1s = {}
    for c in SC:
        p_ = set(normalize_units(P[c]))
        g = GOLD[c]
        t = len(p_ & g)
        tp += t
        fp += len(p_ - g)
        fn += len(g - p_)
        rc = t / len(g) if g else 0.0
        pr = t / len(p_) if p_ else 0.0
        f1s[c] = 2 * pr * rc / (pr + rc) if (pr + rc) > 0 else 0.0
    f1 = round(statistics.mean([f1s[c] for c in SC]), 4)

    out.append("2) 盲法结果：`TP %d / FP %d / FN %d`　**F1 = %.4f**（86 案宏平均）" % (tp, fp, fn, f1))
    out.append("")
    out.append("   参照（均为预测级/历史口径，**不可与上格混算**）：")
    for k, v in REF.items():
        out.append("     %-9s %s  ΔF1 %+.4f" % (k, "%d/%d/%d / %.4f" % v, f1 - v[3]))
    out.append("")
    models = {}
    for c in SC:
        d = json.load(io.open(SRC[c], encoding="utf-8"))
        models[str(d.get("model", "未标注"))] = models.get(str(d.get("model", "未标注")), 0) + 1
    out.append("3) 执行者自报模型分布：%s" % "；".join("%s×%d" % (k, v) for k, v in sorted(models.items())))
    n_up = sum(1 for c in SC
               if json.load(io.open(SRC[c], encoding="utf-8")).get("上游是否被采用"))
    out.append("   上游采用案数（自报）：%d / %d" % (n_up, len(SC)))
    out.append("")

    # ---- 4a) 独立性审计 ----
    eq_gold = sum(1 for c in SC if set(normalize_units(P[c])) == GOLD[c])
    precs = [len(set(normalize_units(P[c])) & GOLD[c]) / float(len(set(normalize_units(P[c]))))
             for c in SC if P[c]]
    sizes = [len(set(normalize_units(P[c]))) for c in SC]
    out.append("4a) 独立性审计：与 gold **集合完全一致** %d/%d = %.1f%%（有效推断通常 <20%%；"
               "若偏高须人工复核是否接触 gold）" % (eq_gold, len(SC), 100.0 * eq_gold / len(SC)))
    out.append("    平均 |P| = %.2f（gold 平均 %.2f）；平均逐案 precision = %.4f"
               % (statistics.mean(sizes), statistics.mean([len(GOLD[c]) for c in SC]),
                  statistics.mean(precs)))
    out.append("")

    # ---- 4b) 泄漏探测 ----
    hist = json.load(io.open(os.path.join(G, "盲法v14r5", "_blind93v14r5_results.json"), encoding="utf-8"))
    same = 0
    for c in SC:
        h = set(normalize_units(hist[c].get("主穴", [])))
        if h and h == set(normalize_units(P[c])):
            same += 1
    rate = same / float(len(SC))
    out.append("4b) 泄漏探测：与历史 as-run（`_blind93v14r5_results.json`）逐案主穴**完全一致** %d/%d = %.1f%%"
               % (same, len(SC), 100 * rate))
    if rate > 0.5:
        out.append("   **⚠ 告警**：一致率 >50%，该批很可能接触过仓库历史结果 → **不得作为盲法结论**，只能登记为「含协议泄漏的上界跑」。")
    else:
        out.append("   未触发告警阈值（50%）。")
    out.append("")

    # ---- 4c) 分层：复诊（链内） vs 单诊 ----
    rule2 = json.load(io.open(os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼",
                                            "PN_followup_rule.json"), encoding="utf-8"))
    chain_ids = set(x for ids in rule2["患者分组(仅多案组)"].values() for x in ids)
    for lbl, sub in (("链内复诊案", [c for c in SC if c in chain_ids]),
                     ("单诊案", [c for c in SC if c not in chain_ids])):
        if sub:
            out.append("4c) %s n=%d：F1 = %.4f　TP/FP/FN = %d/%d/%d"
                       % (lbl, len(sub), statistics.mean([f1s[c] for c in sub]),
                          sum(len(set(normalize_units(P[c])) & GOLD[c]) for c in sub),
                          sum(len(set(normalize_units(P[c])) - GOLD[c]) for c in sub),
                          sum(len(GOLD[c] - set(normalize_units(P[c]))) for c in sub)))
    out.append("")

    # ---- 4d) 链内 gold 自重合度 ----
    js = []
    for ids in rule2["患者分组(仅多案组)"].values():
        ids = sorted(ids, key=lambda x: (int(x.split("_")[1]), x))
        for i in range(1, len(ids)):
            ga, gb = GOLD[ids[i]], GOLD[ids[i - 1]]
            if ga | gb:
                js.append(len(ga & gb) / float(len(ga | gb)))
    if js:
        out.append("4d) 链内相邻 gold Jaccard：均值 %.3f / 中位 %.3f（n=%d）"
                   "——复诊案 gold 高度重复，'沿用上一诊' 在该口径下天然高分，"
                   "故链内 F1 不可单独作为推理能力证据"
                   % (statistics.mean(js), statistics.median(js), len(js)))
    out.append("")

    # ---- 4e) 分支选择字段执行率（仅登记，不计 F1）----
    nb_filled = 0
    nb_none = 0
    for c in SC:
        d = json.load(io.open(SRC[c], encoding="utf-8"))
        bs = str(d.get("分支选择", "") or "").strip()
        if bs and bs != "无多路径分支" and bs.lower() not in ("none", "null", "无"):
            nb_filled += 1
        else:
            nb_none += 1
    out.append("4e) v20.3 分支选择字段执行率：写出分支判据 %d 案 / 写『无多路径分支』 %d 案 / 未写 %d 案"
               "（仅登记执行纪律，不参与 F1）"
               % (nb_filled, nb_none, len(SC) - nb_filled - nb_none))
    out.append("")

    # ---- 5) 逐案 F1 清单 ----
    out.append("5) 逐案 F1 清单（P=盲法主穴数 G=gold 数；按 F1 升序）")
    rows = []
    for c in SC:
        p_ = set(normalize_units(P[c]))
        g = GOLD[c]
        hit = len(p_ & g)
        rc = hit / len(g) if g else 0.0
        pr = hit / len(p_) if p_ else 0.0
        f = 2 * pr * rc / (pr + rc) if (pr + rc) > 0 else 0.0
        rows.append((f, c, len(p_), len(g), hit, len(p_ - g), len(g - p_)))
    for f, c, np_, ng, hit, nfp, nfn in sorted(rows):
        out.append("   %-8s P=%-3d G=%-3d hit=%-3d FP=%-2d FN=%-2d F1=%.4f"
                   % (c, np_, ng, hit, nfp, nfn, f))
    out.append("   （共 %d 案；0 值 %d 案）" % (len(rows), sum(1 for r in rows if r[0] == 0)))
    out.append("")

    out.append("6) 口径纪律：本文件为**盲法级**数字，可与预测级/历史盲法并列，但**不得**表述为临床复现率；")
    out.append("   预测级与盲法级的差值登记为「部署损失」，不得反向用于回调规则后重测同一批。")

    txt = "\n".join(out) + "\n"
    io.open(os.path.join(HERE, a.out), "w", encoding="utf-8", newline="\n").write(txt)
    sys.stdout.buffer.write(txt.encode("utf-8"))
    sys.exit(0)


if __name__ == "__main__":
    main()
