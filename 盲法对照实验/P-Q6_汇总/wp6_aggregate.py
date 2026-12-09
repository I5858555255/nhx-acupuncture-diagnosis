#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP6 汇总：五层仪表盘（L1–L5）＋ 起点对照 ＋ 噪声带 ＋ NOT_RUN/BLOCKED ＋ 不可宣称清单。

纯只读聚合（读取各 WP 已产 JSON/CSV），不触发新 LLM 调用。
输出：P-Q6_汇总/仪表盘.md + dashboard.json
"""
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
EXP = "盲法对照实验"
Q1 = os.path.join(ROOT, EXP, "P-Q1_上限与噪声")
Q2 = os.path.join(ROOT, EXP, "P-Q2_BDRT")
Q3 = os.path.join(ROOT, EXP, "P-Q3_辨证层")
Q4 = os.path.join(ROOT, EXP, "P-Q4_架构干预")
Q5 = os.path.join(ROOT, EXP, "P-Q5_终测")


def jload(p, default=None):
    p = os.path.abspath(p)
    if not os.path.exists(p):
        return default
    try:
        return json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return default


def main():
    d = {"assembled": __import__("datetime").date.today().isoformat()}
    r1abc = jload(os.path.join(Q1, "wp1_1abc_results.json"))
    nb = jload(os.path.join(Q1, "wp1d_noise_band.json"))
    bdrt = jload(os.path.join(Q2, "bdrt_dev_stats.json"))
    l4 = jload(os.path.join(Q3, "l4_results.json"))
    kap = jload(os.path.join(Q3, "kappa_report.json"))
    kap2 = jload(os.path.join(Q3, "kappa_report_r2.json"))
    arms = jload(os.path.join(Q4, "arm_scores.json"))
    wp5 = jload(os.path.join(Q5, "wp5_results.json"))

    d["L1_bdrt"] = bdrt or "NOT_RUN"
    d["L1b"] = (bdrt or {}).get("sourced_coverage_macro")
    d["L2_contract"] = (bdrt or {}).get("L2_contract")
    d["L3_stability"] = ((nb or {}).get("case_stability"))
    d["L3_mde"] = (nb or {}).get("MDE_2sd_sample")
    d["L4"] = ((l4 or {}).get("primary_s47")) or "NOT_RUN"
    d["L4_kappa_r1"] = {k: v.get("kappa") for k, v in (kap or {}).items()} if isinstance(kap, dict) else None
    d["L4_kappa_r2"] = {k: v.get("kappa_r2") for k, v in (kap2 or {}).items()} if isinstance(kap2, dict) else None
    d["L5_ceiling_tiers"] = (r1abc or {}).get("1b_ceiling_tiers")
    d["L5_arm0_macro_band"] = ((nb or {}).get("mean"), (nb or {}).get("min"), (nb or {}).get("max"))
    d["L5_arms"] = arms
    d["L5_achieve_rate_vs_0.5715"] = {k: (round(v["macro86"] / 0.5715, 4) if v.get("macro86") else None)
                                      for k, v in (arms or {}).items() if isinstance(v, dict)}
    d["WP5_final"] = wp5 or "NOT_RUN"
    # F1 勘误（P-R1_勘误/勘误_P-Q.md）：新增 status_v2，不覆盖原字段
    d["status_v2"] = {
        "L1": "INSTRUMENT_UNVERIFIED（dev 覆盖率 98/210：104 计划降档缺口 + 8 无落盘；"
              "非解析失败；10% 人工抽检 NOT_RUN。见 勘误_P-Q.md E3/E4）",
        "L4": "NO_USABLE_BASELINE（κ=编码器 vs 单 LLM；表里/虚实 NOT_RUN；仅参考数字。E6）",
        "L5": "NO_VALID_CEILING（中档 0.5715 为技能实测，循环定义作废，N7。E1；"
               "待 F2-d 医师一致性代理取代）",
        "errata": "盲法对照实验/P-R1_勘误/勘误_P-Q.md",
    }

    not_run = []
    if (nb or {}).get("complete_batches", 0) < 2:
        not_run.append("L3 MDE：K=5 批未全完成（逐批数字已登记）")
    if all((kap2 or {}).get(k, {}).get("pass_0.8") in (False, None)
            for k in ("表里", "虚实")):
        not_run.append("L4 表里/虚实维三维一致率：κ-r2 门槛 FAIL"
                       "（表里 −0.1204、虚实 0.5241 < 0.8，PREREG §1.6 规定 NOT_RUN；"
                       "仅寒热 0.8075 PASS 产基线）")
    if not wp5:
        not_run.append("WP5 终测：待执行")
    d["NOT_RUN_BLOCKED"] = not_run + [
        "外部 holdout（§33 永久 BLOCKED）",
        "gpt-5.x 等 OpenAI 档（401 不可用，历史登记）",
        "可互替穴对等价类（N2 禁止 gold 反推，NOT_MEASURED）",
    ]

    os.makedirs(os.path.join(ROOT, EXP, "P-Q6_汇总"), exist_ok=True)
    json.dump(d, io.open(os.path.join(ROOT, EXP, "P-Q6_汇总", "dashboard.json"), "w",
                         encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    print(json.dumps(d, ensure_ascii=False, indent=1)[:2500])


if __name__ == "__main__":
    main()
