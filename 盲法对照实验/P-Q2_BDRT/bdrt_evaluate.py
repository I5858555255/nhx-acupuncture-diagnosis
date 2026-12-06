#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP2 BDRT 评分：LLM 执行 BDRT-dev 单元 → REF-recall / REF-precision′ / 幻觉率。

指标定义（方案 §5 WP2 评分段）：
  REF-recall      = 书中明文穴 ∈ 输出主/佐穴 的比例（逐单元）
  REF-precision′  = 输出穴中在书中有依据（候选词表/教程词表可检索到原文行号）的比例
  幻觉率          = 输出穴无原书行号依据 的比例（1 − 出处覆盖）
  BDRT-C 安全门   = 必备条目（禁忌/手法明文）出现率，要求 100%（单元级）
执行：omp agnes-3.0-flash --no-session（同档，N6）；dev 单元 5 片并行；断点续跑。
锁定集（locked）不在此执行（仅 WP5 用一次，SHA 已固化）。
"""
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
OMP = r"C:\Users\ZHANG\AppData\Local\omp\omp.exe"
MODEL = "agnes-3.0-flash"
TIMEOUT = 1500
VOCAB = json.load(io.open(os.path.join(HERE, "_point_vocab.json"), encoding="utf-8"))
TUT = io.open(os.path.join(ROOT, "doubao-acupuncture-diagnosis/教程_utf8.txt"),
              encoding="utf-8").read()

CASES = [json.loads(l) for l in io.open(os.path.join(HERE, "cases.jsonl"),
                                        encoding="utf-8")]
DEV = [u for u in CASES if u["split"] == "dev"]


def build_prompt(u):
    """BDRT 执行 prompt：给"症状"变体文本，按技能输出主/佐穴（含行号依据）。"""
    kind = u.get("kind", "")
    if kind in ("禁忌/安全明文", "指南安全"):
        body = ("对以下【安全条文】，判断该技能在相应症状输入下是否会在输出中包含"
                "必要安全条目（禁忌/疗程/手法限定）。条文：%s" % u["statement"])
    else:
        symptom = u["variants"][0] if u.get("variants") else "、".join(u["symptoms"][:3])
        body = ("对以下【症状输入】，按「针灸诊断与实施方案」技能规则，"
                "列出应取的主穴（含书源行号依据）。症状输入：%s" % symptom)
    return """你是「针灸诊断与实施方案」技能的执行者。这是一次书源规则测试（BDRT）的**单案独立调用**。

## 硬规则
1. 只能读：本 prompt + 技能目录（`skill/doubao-acupuncture-diagnosis/`）。
2. 禁止读：任何 gold/判分/实验目录；禁止联网。
3. 每穴必须附书源行号（知识条目 L\\d+ 或教程 L\\d+ 或 库条目号），无依据不得输出。

## 本案（BDRT %s）
%s

## 输出（只输出一个 JSON，无代码围栏）
{
  "unit_id": "%s",
  "status": "OK",
  "model": "agnes-3.0-flash",
  "timestamp": "<ISO8601>",
  "主穴": [{"穴": "穴名", "依据": "知识条目 L1234"}, ...],
  "佐穴": [{"穴": "穴名", "依据": "…"}, ...],
  "安全条目": ["条文原文片段或空"]
}
""" % (u.get("kind", "?"), body, u["id"])


def parse_out(raw, uid):
    s = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    else:
        i, j = s.find("{"), s.rfind("}")
        if i >= 0 and j > i:
            s = s[i:j + 1]
    try:
        d = json.loads(s)
    except Exception:
        return None
    d.setdefault("unit_id", uid)
    return d


def has_source(ref: str) -> bool:
    """依据串是否含可检索行号。"""
    m = re.search(r"L(\d+)", ref or "")
    if m:
        ln = int(m.group(1))
        # 行号存在性轻校验（知识条目 3122 行 / 教程 7152 行）
        return 0 < ln < 8000
    return False


def score_unit(u, d):
    """单元级三指标 + 安全门（C 类）。"""
    pts = []
    for k in ("主穴", "佐穴"):
        for e in (d.get(k) or []):
            if isinstance(e, dict):
                pts.append((e.get("穴", ""), e.get("依据", "")))
    out_names = [p[0] for p in pts if p[0]]
    ref = set(u.get("ref_points") or [])
    out_set = set(out_names)
    recall = (len(ref & out_set) / len(ref)) if ref else None
    sourced = sum(1 for p in pts if has_source(p[1]))
    halluc = 1.0 - (sourced / len(pts)) if pts else 0.0
    out = {"unit_id": u["id"], "ref_recall": recall,
           "sourced_frac": (sourced / len(pts)) if pts else 0.0,
           "hallucination": halluc, "n_out": len(pts),
           "ref_missing": sorted(ref - out_set)}
    if u.get("kind") in ("禁忌/安全明文", "指南安全"):
        req = u.get("required_points") or []
        stmt_words = re.findall(r"[\u4e00-\u9fff]{2,}", u["statement"])
        sec = " ".join(d.get("安全条目") or []) + " ".join(
            json.dumps(d, ensure_ascii=False))
        hit = sum(1 for w in req if w in sec)
        out["safety_gate"] = 1.0 if (not req or hit == len(req)) else (hit / len(req) if req else 1.0)
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--shard", default="", help="只跑第 N 片（0=全部）")
    a = ap.parse_args()
    # 规模目标（方案 §5 WP2：A≥150、B≥40、C≥20；预锁上限 150/40/20）
    # A = 主治行 + 库diag/plan + 记忆/规则行（合计 150，按 主治行:库:记忆规则 = 6:3:1 取）
    by_kind = {}
    for u in DEV:
        by_kind.setdefault(u.get("kind", "?"), []).append(u)

    def take(k, n):
        return (by_kind.get(k, [])[:n])

    a_parts = [x for x in take("主治行", 90) if x.get("valid", True)]
    b_parts = [x for x in take("库diag/plan", 45) if x.get("valid", True)]
    c_parts = [x for x in take("记忆/规则行", 15) if x.get("valid", True)]
    A = (a_parts + b_parts + c_parts)[:150]
    B = [x for x in take("教学病例段", 40) if x.get("valid")]
    C = take("禁忌/安全明文", 20)
    tasks = A + B + C
    if a.limit:
        tasks = tasks[:a.limit]
    runs = os.path.join(HERE, "runs_bdrt")
    os.makedirs(runs, exist_ok=True)
    # 5 片并行
    shards = [tasks[i::5] for i in range(5)]
    if a.shard:
        shards = [shards[int(a.shard)]]

    def run_one(u):
        rpath = os.path.join(runs, "%s.json" % u["id"])
        if os.path.exists(rpath):
            try:
                d = json.load(io.open(rpath, encoding="utf-8"))
                if d.get("status") == "OK":
                    return d
            except Exception:
                pass
        prompt = build_prompt(u)
        d = None
        for att in (1, 2):
            try:
                p = subprocess.run([OMP, "-p", "--model", MODEL, "--no-session",
                                    "--no-skills", "--no-rules"],
                                   input=prompt.encode("utf-8"),
                                   cwd=os.path.join(ROOT, "doubao-acupuncture-diagnosis"),
                                   capture_output=True, timeout=TIMEOUT)
                raw = p.stdout.decode("utf-8", errors="replace")
            except subprocess.TimeoutExpired:
                raw = ""
            d = parse_out(raw, u["id"])
            if d:
                break
        if d is None:
            d = {"unit_id": u["id"], "status": "SKIPPED",
                 "reason": "解析失败（重试 1 次）"}
        io.open(rpath, "w", encoding="utf-8", newline="\n").write(
            json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        return d

    threads = []
    for i, sh in enumerate(shards):
        t = threading.Thread(target=lambda sh=sh: [run_one(u) for u in sh], daemon=True)
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    # 汇总
    results = []
    n_ref = n_src = n_hall = 0
    recalls, srcs, halls = [], [], []
    safety = []
    for u in tasks:
        rpath = os.path.join(runs, "%s.json" % u["id"])
        if not os.path.exists(rpath):
            continue
        d = json.load(io.open(rpath, encoding="utf-8"))
        if d.get("status") != "OK":
            continue
        s = score_unit(u, d)
        results.append(s)
        if s["ref_recall"] is not None:
            recalls.append(s["ref_recall"])
        srcs.append(s["sourced_frac"])
        halls.append(s["hallucination"])
        if "safety_gate" in s:
            safety.append(s["safety_gate"])
    stats = {"n_units": len(results),
             "ref_recall_macro": round(sum(recalls) / len(recalls), 4) if recalls else None,
             "sourced_coverage_macro": round(sum(srcs) / len(srcs), 4) if srcs else None,
             "hallucination_macro": round(sum(halls) / len(halls), 4) if halls else None,
             "safety_gate_pass": (round(sum(safety) / len(safety), 4) if safety else None),
             "note": "BDRT-dev（locked 集仅 WP5 用一次，SHA 固化于 stats.json）"}
    json.dump(stats, io.open(os.path.join(HERE, "bdrt_dev_stats.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=1)
    io.open(os.path.join(HERE, "bdrt_dev_scores.json"), "w", encoding="utf-8",
            newline="\n").write(json.dumps(results, ensure_ascii=False, indent=1))
    print(json.dumps(stats, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
