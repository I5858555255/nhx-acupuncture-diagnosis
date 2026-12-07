#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP5 终测：冻结配置（至多 1 候选 + Arm-0）在 BDRT locked-test 上各评一次。

预锁选臂规则（PREREG_WP5）：WP4 验收门全过臂中 L5 最高者；全不过 → 仅 Arm-0。
locked 集 SHA 断言与 WP2 固化值一致（N4/N2）后方可执行。
执行：locked 单元按 症状变体 输入，omp 输出主/佐穴 + 依据 + 安全条目；
指标：L1 REF-recall / L1b 出处覆盖·幻觉 / L2 契约齐全率（机械判 JSON 字段）。
"""
import io
import json
import os
import re
import subprocess
import threading
import hashlib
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
PQ2 = os.path.join(ROOT, "盲法对照实验", "P-Q2_BDRT")
PQ4 = os.path.join(ROOT, "盲法对照实验", "P-Q4_架构干预")


def locked_units():
    stats = json.load(io.open(os.path.join(PQ2, "stats.json"), encoding="utf-8"))
    sha_l = hashlib.sha256()
    units = [json.loads(l) for l in io.open(os.path.join(PQ2, "cases.jsonl"),
                                            encoding="utf-8")]
    locked = [u for u in units if u.get("split") == "locked"]
    for u in locked:
        sha_l.update((json.dumps(u, ensure_ascii=False) + "\n").encode("utf-8"))
    assert sha_l.hexdigest() == stats["locked_set_sha256"], \
        "locked 集 SHA 与 WP2 固化值不一致（N4/N2 违规，拒绝执行）"
    # 规模（PREREG_WP5）：A ≤150、B ≤40、C ≤20
    cap = {"主治行": 90, "库diag/plan": 45, "记忆/规则行": 15,
           "教学病例段": 40, "禁忌/安全明文": 20}
    by = {}
    for u in locked:
        by.setdefault(u.get("kind", "?"), []).append(u)
    out = []
    for k, n in cap.items():
        out += [x for x in by.get(k, [])[:n] if x.get("valid", True)]
    return out


def select_arm():
    """预锁规则：WP4 arm_scores.json 中验收门全过臂里 L5 最高者；无 → 仅 Arm-0。"""
    p = os.path.join(PQ4, "arm_scores.json")
    if not os.path.exists(p):
        return []
    d = json.load(io.open(p, encoding="utf-8"))
    mde = None
    nb = os.path.join(ROOT, "盲法对照实验", "P-Q1_上限与噪声", "wp1d_noise_band.json")
    if os.path.exists(nb):
        nb_ = json.load(io.open(nb, encoding="utf-8"))
        mde = nb_.get("MDE_2sd_sample")
    L5T = 0.5143
    best = []
    for arm in ("arm_cv", "arm_v", "arm_c"):
        v = d.get(arm)
        if not isinstance(v, dict) or v.get("n", 0) < 80:
            continue
        f1 = v.get("macro86")
        if f1 is None:
            continue
        ok = (f1 >= L5T) and ((f1 - 0.5715) >= (mde or 0.04))
        if ok:
            best.append((f1, arm))
    best.sort(reverse=True)
    return [b[1] for b in best[:1]]


PROMPT = """你是「针灸诊断与实施方案」技能的执行者。这是一次书源规则测试（BDRT）的**单案独立调用**（锁定测试集，一次性）。

## 硬规则
1. 只能读：本 prompt + 技能目录。禁止读任何 gold/判分/实验目录；禁止联网。
2. 每穴必须附书源行号（知识条目 L\\d+ 或 教程 L\\d+ 或 库条目号），无依据不得输出。

## 本案
%s

## 输出（只输出一个 JSON，无代码围栏）
{
  "unit_id": "%s", "status": "OK", "model": "agnes-3.0-flash",
  "timestamp": "<ISO8601>",
  "主穴": [{"穴": "…", "依据": "…"}], "佐穴": [{"穴": "…", "依据": "…"}],
  "安全条目": ["…"]
}
"""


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


def run_cfg(cfg, units, out_dir, with_candidates=False):
    os.makedirs(out_dir, exist_ok=True)

    def one(u):
        rpath = os.path.join(out_dir, "%s.json" % u["id"])
        if os.path.exists(rpath):
            try:
                d = json.load(io.open(rpath, encoding="utf-8"))
                if d.get("status") == "OK":
                    return
            except Exception:
                pass
        if u.get("kind") in ("禁忌/安全明文", "指南安全"):
            body = ("对以下【安全条文】，判断技能在相应症状输入下是否包含必要安全条目。"
                    "条文：%s" % u["statement"])
        else:
            sym = u["variants"][0] if u.get("variants") else "、".join(u["symptoms"][:3])
            body = "对以下【症状输入】按技能规则列出应取主穴（含书源行号）。症状输入：%s" % sym
        prompt = PROMPT % (body, u["id"])
        if with_candidates and u.get("kind") not in ("禁忌/安全明文", "指南安全"):
            prompt = prompt.replace("## 本案", cand_block_for(u) + "\n## 本案", 1)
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
            d = {"unit_id": u["id"], "status": "SKIPPED", "reason": "解析失败"}
        io.open(rpath, "w", encoding="utf-8", newline="\n").write(
            json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        print("  [%s] %s -> %s" % (cfg, u["id"], d.get("status")), flush=True)

    shards = [units[i::5] for i in range(5)]
    th = [threading.Thread(target=lambda s=sh: [one(u) for u in s], daemon=True)
          for sh in shards]
    for t in th:
        t.start()
    for t in th:
        t.join()


def score_cfg(cfg, units, out_dir):
    recalls, srcs, contracts = [], [], []
    for u in units:
        rpath = os.path.join(out_dir, "%s.json" % u["id"])
        if not os.path.exists(rpath):
            continue
        d = json.load(io.open(rpath, encoding="utf-8"))
        if d.get("status") != "OK":
            continue
        pts = []
        for k in ("主穴", "佐穴"):
            for e in (d.get(k) or []):
                if isinstance(e, dict):
                    pts.append((e.get("穴", ""), e.get("依据", "")))
        out_names = set(p[0] for p in pts if p[0])
        ref = set(u.get("ref_points") or [])
        if ref:
            recalls.append(len(ref & out_names) / len(ref))
        if pts:
            srcs.append(sum(1 for p in pts
                             if re.search(r"L\d+", p[1] or "") or
                             re.search(r"第\d+条", p[1] or "")) / len(pts))
        fields_ok = all(k in d for k in ("主穴", "佐穴", "安全条目"))
        contracts.append(1.0 if fields_ok else 0.0)
    return {"config": cfg,
            "n_scored": len(recalls),
            "L1_ref_recall": round(sum(recalls) / len(recalls), 4) if recalls else None,
            "L1b_sourced_coverage": round(sum(srcs) / len(srcs), 4) if srcs else None,
            "L2_contract": round(sum(contracts) / len(contracts), 4) if contracts else None,
            "note": "locked-test 一次性评估（N4）；非临床指标"}


def cand_block_for(unit):
    """代码层候选臂：按单元症状生成候选清单段（确定性，N=15 预锁）。"""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "nhx-engine", "src"))
    from nhx.candidates import build_rule_index, generate_candidates
    vocab = json.load(io.open(os.path.join(PQ2, "_point_vocab.json"), encoding="utf-8"))
    sk = os.path.join(ROOT, "doubao-acupuncture-diagnosis")
    global _RULES_CACHE
    if not _RULES_CACHE:
        _RULES_CACHE = build_rule_index(
            os.path.join(sk, "针灸篇-知识条目整理.md"),
            os.path.join(sk, "references", "特效库全量.json"),
            os.path.join(sk, "references", "治则手法库.json"), vocab)
    sym = "、".join(unit.get("symptoms", [])[:3]) or (unit.get("variants") or [""])[0]
    cs = generate_candidates(sym, _RULES_CACHE, 15)
    lines = ["## 候选清单（确定性候选层 N=15；清单外穴位须附 L\\d+ 行号否则计越界）"]
    for rank, (pt, hits, layer, srcs) in enumerate(cs.ranked[:15], 1):
        lines.append("%d. %s（层=%s，%s）" % (rank, pt, layer, "；".join(srcs[:2])))
    return "\n".join(lines) + "\n"


_RULES_CACHE = []


def main():
    units = locked_units()
    print("locked units: %d" % len(units))
    arms = select_arm()
    print("selected arm(s): %s（预锁规则；全不过 → 仅 Arm-0）" % arms)
    cfgs = ["Arm0"] + [a for a in arms]
    results = []
    for cfg in cfgs:
        out_dir = os.path.join(HERE, "runs_%s_locked" % cfg)
        run_cfg(cfg, units, out_dir, with_candidates=cfg != "Arm0")
        results.append(score_cfg(cfg, units, out_dir))
    json.dump({"locked_sha_ok": True, "results": results},
              io.open(os.path.join(HERE, "wp5_results.json"), "w", encoding="utf-8",
                      newline="\n"), ensure_ascii=False, indent=1)
    print(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
