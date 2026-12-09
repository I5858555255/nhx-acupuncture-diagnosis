#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""F0 配对重算（PREREG_PR0；EXPLORATORY——不改变 WP4 门 ② 裁定）。

逐案 Δ = 处理臂该案 F1 − 该案 Arm-0 五次运行 F1 均值；两层自助法
（层1 案例有放回 n 次；层2 每案基线对 5 次运行有放回取 5 求均；B=10000，
seed=20261209）；符号检验（精确二项）/ Wilcoxon 符号秩（正态近似）/
单诊56·复诊30 分层 / 受益受损前 5（仅描述）。
只读 P-Q4/arm_scores.json 的逐案 F1（canonical 唯一口径，定稿 3eb986c），
0 次 LLM 调用；输出 pr0_results.json + 报告首页 SHA-256。
"""
import hashlib
import io
import json
import math
import os
import random
from math import exp, lgamma

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT

ARM_SCORES = os.path.join(ROOT, "盲法对照实验", "P-Q4_架构干预", "arm_scores.json")
RULE = json.load(io.open(os.path.join(
    ROOT, "blind法对照实验", "P-N_开放重提炼", "PN_followup_rule.json"),
    encoding="utf-8"))
REVISIT = set()
for _ids in RULE["患者分组(仅多案组)"].values():
    REVISIT |= set(_ids)
SINGLE = None  # 单诊 = SC 中非复诊，由 main 逐案判
SEED = 20261209
B = 10000


def binom_two_sided(n, k, p=0.5):
    """双侧精确二项 p 值（无 scipy 依赖；k 取较小侧）。"""
    if n <= 0:
        return 1.0
    k = min(k, n - k)

    def c(n_, k_):
        return exp(lgamma(n_ + 1) - lgamma(k_ + 1) - lgamma(n_ - k_ + 1))

    tail = sum(c(n, i) * p ** n for i in range(k + 1))
    return min(1.0, 2 * tail)


def sign_test(vals):
    pos = sum(1 for v in vals if v > 0)
    neg = sum(1 for v in vals if v < 0)
    n = pos + neg
    return {"pos": pos, "neg": neg, "zero": len(vals) - n, "n": n,
            "p_two_sided_exact": round(binom_two_sided(n, min(pos, neg)), 4)}


def _norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def wilcoxon_signed_rank(vals):
    """Wilcoxon 符号秩；W+ 正态近似双侧 p（并列秩取均值、零丢弃）。"""
    nz = [v for v in vals if v != 0]
    m = len(nz)
    if m == 0:
        return {"W_plus": 0, "p": 1.0, "n": 0}
    ranks = [0.0] * m
    i = 0
    while i < m:
        j = i
        while j + 1 < m and abs(nz[j + 1]) == abs(nz[i]):
            j += 1
        avg = (i + j) / 2.0 + 1.0  # 1-based 平均秩
        for t in range(i, j + 1):
            ranks[t] = avg
        i = j + 1
    w_plus = sum(ranks[t] for t in range(m) if nz[t] > 0)
    mu = m * (m + 1) / 4.0
    sigma2 = m * (m + 1) * (2 * m + 1) / 24.0
    if sigma2 == 0:
        return {"W_plus": w_plus, "p": 1.0, "n": m}
    z = (w_plus - mu) / math.sqrt(sigma2)
    return {"W_plus": round(w_plus, 2), "p": round(min(1.0, 2 * (1 - _norm_cdf(abs(z)))), 4),
            "n": m}


def two_layer_bootstrap(common, treat_f1, base_runs, rng):
    """层1 案例有放回 n 次；层2 每案基线对 5 次运行有放回取 5 求均。"""
    boot = []
    ids = list(common)
    n = len(ids)
    for _ in range(B):
        tot = 0.0
        for _i in range(n):
            c = ids[rng.randrange(n)]
            r = base_runs[c]
            mean_base = sum(r[rng.randrange(5)] for _ in range(5)) / 5.0
            tot += (treat_f1[c] - mean_base)
        boot.append(tot / n)
    boot.sort()
    return [round(boot[int(0.025 * B)], 4), round(boot[int(0.975 * B)], 4)]


def key(c):
    return (int(c.split("_")[0]), int(c.split("_")[1]))


def strat_delta(deltas, common):
    single = [deltas[c] for c in common if c not in REVISIT]
    revisit = [deltas[c] for c in common if c in REVISIT]
    return {
        "single56": {"n": len(single), "mean_delta": round(sum(single) / len(single), 4) if single else None},
        "revisit30": {"n": len(revisit), "mean_delta": round(sum(revisit) / len(revisit), 4) if revisit else None},
    }


def main():
    a = json.load(io.open(ARM_SCORES, encoding="utf-8"))
    arm0 = {k: a["arm0_k%d" % k]["per_case"] for k in range(1, 6)}
    common0 = set.intersection(*[set(v) for v in arm0.values()])
    base_runs0 = {c: [float(arm0[k][c]) for k in range(1, 6)] for c in common0}

    out = {
        "EXPLORATORY": "**不改变 WP4 预注册门 ② 裁定（全臂仅报告）**——本任务为探索性配对重算",
        "seed": SEED, "bootstrap_B": B,
        "n_common_arm0_5run": len(common0),
        "cases_excluded_no_full_arm0": sorted(
            set(a["arm_v"]["per_case"]) - common0, key=key),
        "excluded_reason": "该案缺 Arm-0 某次运行的逐案 F1（对应批 SKIPPED，见 arm_scores.json）",
        "arms": {}
    }
    rng = random.Random(SEED)

    def emit(name, treat_f1, common, base_runs, miss):
        deltas = {c: round(treat_f1[c] - sum(base_runs[c]) / 5.0, 4) for c in common}
        dvals = [deltas[c] for c in common]
        point = round(sum(dvals) / len(dvals), 4)
        ci = two_layer_bootstrap(common, treat_f1, base_runs, rng)
        out["arms"][name] = {
            "n": len(common), "missing_cases": miss,
            "mean_delta_point": point, "bootstrap95CI_mean_delta": ci,
            "sign_test": sign_test(dvals), "wilcoxon": wilcoxon_signed_rank(dvals),
            "strata": strat_delta(deltas, common),
            "top5_gain": {c: deltas[c] for c in
                          sorted(common, key=lambda c: -deltas[c])[:5]},
            "top5_loss": {c: deltas[c] for c in
                         sorted(common, key=lambda c: deltas[c])[:5]},
        }
        print("%s: n=%d meanΔ=%s 95CI=%s sign_p=%s wil_p=%s"
              % (name, len(common), point, ci,
                 out["arms"][name]["sign_test"]["p_two_sided_exact"],
                 out["arms"][name]["wilcoxon"]["p"]))

    # Arm-V（逐案，0 次额外调用，复用 WP1d）
    pv = a["arm_v"]["per_case"]
    common_v = common0 & set(pv)
    emit("arm_v", {c: float(pv[c]) for c in common_v}, common_v,
         base_runs0, sorted(set(pv) - common0, key=key))

    # Arm-CV（投票聚合，逐案）
    pcv = a["arm_cv"]["per_case"]
    common_cv = common0 & set(pcv)
    emit("arm_cv", {c: float(pcv[c]) for c in common_cv}, common_cv,
         base_runs0, sorted(set(pcv) - common0, key=key))

    # Arm-C 5 遍均值（逐案；k1 完整、k2–k5 部分 → 交集更小）
    c_pc = [a["arm_c_k%d" % k]["per_case"] for k in range(1, 6)]
    common_c = common0 & set.intersection(*[set(m) for m in c_pc])
    treat_c = {c: sum(float(m[c]) for m in c_pc) / 5.0 for c in common_c}
    miss_c = sorted(set.union(*[set(m) for m in c_pc]) - common0, key=key)
    base_runs_c = {c: [float(arm0[k][c]) for k in range(1, 6)] for c in common_c}
    emit("arm_c_mean5", treat_c, common_c, base_runs_c, miss_c)

    out["note"] = ("两层自助法：层1 案例有放回抽 n；层2 每案基线对 5 次运行有放回取 5 求均，"
                   "同时覆盖案例抽样方差与执行噪声。EXPLORATORY——不改变 WP4 门 ② 裁定，"
                   "亦不得据此上调任何已发布结论。")
    dst = os.path.join(HERE, "pr0_results.json")
    # SHA 记录"加入 sha 字段之前"的 payload（可复跑自洽）
    payload = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    h = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    out["sha256_pre_sha_payload"] = h
    io.open(dst, "w", encoding="utf-8", newline="\n").write(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print("sha256(pr0_results.json) =", h)


if __name__ == "__main__":
    main()
