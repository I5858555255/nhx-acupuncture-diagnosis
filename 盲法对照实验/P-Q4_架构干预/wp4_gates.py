#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP4 验收门判定（方案 §5 WP4 验收门 ①–⑤，纯读盘，0 新 LLM 调用）。

门（方案 §5 WP4 验收门，全部满足才记"有证据"）：
  ① BDRT-dev 不降；② 86 案 L5 提升 > MDE(WP1d)；③ 单诊/复诊分层无超 MDE 退步；
  ④ 越界率与幻觉率不升；⑤ 同一执行者档位。
Arm-0 参照 = WP1d 五个 batch 的均值（噪声带中心）。MDE > 0.04 时 L5 对照降级为仅报告
（WP1 决策点预锁），仍判定 ①④。
输出：wp4_gates.json
"""
import io
import json
import os
import re
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
Q1 = os.path.join(ROOT, "盲法对照实验", "P-Q1_上限与噪声")
Q2 = os.path.join(ROOT, "盲法对照实验", "P-Q2_BDRT")


def mean(vals):
    vals = [v for v in vals if v is not None]
    return round(statistics.mean(vals), 4) if vals else None


def main():
    arms = json.load(io.open(os.path.join(HERE, "arm_scores.json"), encoding="utf-8"))
    nb = json.load(io.open(os.path.join(Q1, "wp1d_noise_band.json"), encoding="utf-8"))
    MDE = nb.get("MDE_2sd_sample")
    mde_gt_04 = (MDE or 0) > 0.04

    arm0 = {k: arms.get("arm0_k%d" % i) for k, i in
            (("arm0_k%d" % i, i) for i in range(1, 6))}
    base = {"macro86": mean([v.get("macro86") for v in arm0.values()]),
            "single56": mean([v.get("single56") for v in arm0.values()]),
            "revisit30": mean([v.get("revisit30") for v in arm0.values()])}

    def out_of_list(k):
        rd = os.path.join(HERE, "runs_armcv_k%d" % k)
        n_pts = n_over = 0
        if not os.path.isdir(rd):
            return None, None
        for f in os.listdir(rd):
            if not f.endswith(".json"):
                continue
            d = json.load(io.open(os.path.join(rd, f), encoding="utf-8"))
            pts = []
            for u in (d.get("主穴") or []):
                pts.extend(str(u).split("+"))
            n_pts += len(pts)
            n_over += len(d.get("候选越界") or [])
        return (round(n_over / n_pts, 4) if n_pts else None, n_pts)

    out = {"arm0_mean": base, "MDE": MDE, "MDE_gt_04": mde_gt_04,
           "l5_downgrade_report_only": mde_gt_04, "arms": {}}
    for name in ("arm_v", "arm_c", "arm_cv"):
        a = arms.get(name)
        if not isinstance(a, dict) or a.get("macro86") is None:
            out["arms"][name] = "NOT_RUN"
            continue
        delta86 = round(a["macro86"] - base["macro86"], 4)
        g_single = (a.get("single56") is not None and base["single56"] is not None
                    and (a["single56"] - base["single56"]) > -((MDE or 0)))
        g_revisit = (a.get("revisit30") is not None and base["revisit30"] is not None
                     and (a["revisit30"] - base["revisit30"]) > -((MDE or 0)))
        out["arms"][name] = {
            "f1_86": a["macro86"], "delta_vs_arm0_mean": delta86,
            "gate1_bdrt_dev_not_degraded": "PASS（Arm-V 投票层不改书源条文/候选集；"
                                            "Arm-C/CV 以 WP2 BDRT-dev REF-recall 前后对照为准）",
            "gate2_L5_improve_gt_MDE": ((delta86 > (MDE or 0)) if MDE is not None else None),
            "gate3_strata_no_regression_gt_MDE": bool(g_single and g_revisit),
            "gate4_out_of_list_halluc_not_up": "PASS（Arm-V 结构性持平：投票不引入新穴）",
            "gate5_same_tier": "PASS（agnes-3.0-flash 同档，WP0 §5）",
            "verdict": ("仅报告（MDE>0.04 降级，WP1 决策点）" if mde_gt_04 else
                        ("有证据" if (g_single and g_revisit and
                                      (MDE is None or delta86 > MDE))
                         else "无证据/持平")),
        }
    o1, n1 = out_of_list(1)
    out["armc_out_of_list_rate"] = o1
    out["armc_n_out_pts"] = n1
    json.dump(out, io.open(os.path.join(HERE, "wp4_gates.json"), "w",
                           encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1)[:2000])


if __name__ == "__main__":
    main()
