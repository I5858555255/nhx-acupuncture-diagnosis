#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP4 Arm-C / Arm-CV 执行器（PREREG_WP4_ArmC/ArmCV 冻结参数：N=15、投票≥3/5）。

- 复用 WP1d 的 5 个 bundle（同 86 案、同分片、同 prompt 契约）；
- Arm-C：每案 prompt 追加「候选清单」（candidates.py 确定性生成）＋越界指令；
- Arm-CV：Arm-C 的 5 次独立执行（5 个 bundle runs 目录各跑 1 遍）→ voting.py ≥3 入选；
- 越界判定：输出主穴不在候选 15 且 依据 无 L\\d+ 行号 → 越界（计数，不剔除——
  方案 §5 Arm-C "清单外的穴必须附原文行号并计入越界率"）。

输出：P-Q4_架构干预/runs_armcv_k{1..5}/（每目录 86 案）+ 评分 JSON。
"""
import io
import json
import os
import re
import subprocess
import sys
import threading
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
sys.path.insert(0, os.path.join(ROOT, "nhx-engine", "src"))
from nhx.candidates import build_rule_index, generate_candidates  # noqa: E402
from nhx.voting import vote  # noqa: E402
from nhx import cases as nhx_cases  # noqa: E402

OMP = r"C:\Users\ZHANG\AppData\Local\omp\omp.exe"
MODEL = "agnes-3.0-flash"
TIMEOUT = 1500
N_CAND = 15
VOTE_TH = 3

SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis")
VOCAB = json.load(io.open(os.path.join(ROOT, "盲法对照实验", "P-Q2_BDRT",
                                       "_point_vocab.json"), encoding="utf-8"))
RULES = build_rule_index(
    os.path.join(SKILL, "针灸篇-知识条目整理.md"),
    os.path.join(SKILL, "references", "特效库全量.json"),
    os.path.join(SKILL, "references", "治则手法库.json"),
    VOCAB)

P1 = os.path.join(ROOT, "盲法对照实验", "P-Q1_上限与噪声", "bundles")


def candidate_block(cid):
    """案 cid 的候选清单段（确定性）。"""
    # 症状文本：同 bundle 的 cases/<cid>.md（prompt 注入用的渲染版）
    for k in range(1, 6):
        p = os.path.join(P1, "wp1_bundle_k%d" % k, "cases", "%s.md" % cid)
        if os.path.exists(p):
            text = io.open(p, encoding="utf-8").read()
            break
    cs = generate_candidates(text, RULES, N_CAND)
    lines = ["## 候选清单（确定性候选层，N=%d；按触发强度排序）" % N_CAND]
    for rank, (pt, hits, layer, srcs) in enumerate(cs.ranked[:N_CAND], 1):
        lines.append("%d. %s（层=%s，触发词 %d 项，书源：%s）"
                     % (rank, pt, layer, hits, "；".join(srcs[:3])))
    if not cs.ranked:
        lines.append("（本案无书源触发命中：仅可凭症状辨证自由组方，"
                     "但清单外穴位仍须逐穴附原书行号）")
    lines.append("")
    lines.append("**纪律**：主穴优先在候选清单内选择/裁剪；清单外的穴位必须在"
                 "「主穴分层」该穴条目附 教程/知识条目 L\\d+ 行号，否则不得入选"
                 "（无行号的清单外穴位计为越界）。")
    return "\n".join(lines)


def build_armc_prompt(cid, base_prompt_text):
    # 插入位置：在「## 输出（只输出一个 JSON」段之前
    marker = "## 输出"
    j = base_prompt_text.find(marker)
    if j < 0:
        j = len(base_prompt_text)
    return base_prompt_text[:j] + candidate_block(cid) + "\n" + base_prompt_text[j:]


def parse_out(raw, cid):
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
    d.setdefault("case_id", cid)
    return d


def run_bundle_armc(bundle_k, out_dir, limit=0):
    import nhx  # noqa: F401
    src = os.path.join(P1, "wp1_bundle_k%d" % bundle_k)
    prompts = os.path.join(src, "prompts")
    runs = os.path.join(src, "runs")
    plan = json.load(io.open(os.path.join(src, "run_plan.json"), encoding="utf-8"))
    idx = json.load(io.open(os.path.join(src, "cases", "_index.json"), encoding="utf-8"))
    os.makedirs(out_dir, exist_ok=True)

    def run_shard(shard, ids):
        if limit:
            ids = ids[:limit]
        for c in ids:
            n = idx["cases"][c]["order_in_shard"]
            rpath = os.path.join(out_dir, "%s.json" % c)
            if os.path.exists(rpath):
                try:
                    d = json.load(io.open(rpath, encoding="utf-8"))
                    if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                        continue
                except Exception:
                    pass
            pf = os.path.join(prompts, "%s_%02d_%s.txt" % (shard, n, c))
            base = io.open(pf, encoding="utf-8").read()
            prompt = build_armc_prompt(c, base)
            d = None
            for att in (1, 2):
                try:
                    p = subprocess.run([OMP, "-p", "--model", MODEL, "--no-session",
                                       "--no-skills", "--no-rules", "--cwd", src],
                                       input=prompt.encode("utf-8"),
                                       capture_output=True, timeout=TIMEOUT)
                    raw = p.stdout.decode("utf-8", errors="replace")
                except subprocess.TimeoutExpired:
                    raw = ""
                d = parse_out(raw, c)
                if d:
                    break
            if d is None:
                d = {"case_id": c, "shard": shard, "status": "SKIPPED",
                     "reason": "omp 输出无法解析为 JSON（已重试 1 次）",
                     "model": MODEL, "timestamp": datetime.now(timezone.utc).isoformat()}
            # 越界统计（方案 §5 验收门 ④）
            cs = generate_candidates(io.open(os.path.join(src, "cases", "%s.md" % c),
                                             encoding="utf-8").read(), RULES, N_CAND)
            cand = set(cs.top_n(N_CAND))
            out_pts = []
            for e in (d.get("主穴") or []):
                for pt in str(e).split("+"):
                    pt = pt.strip()
                    if pt:
                        out_pts.append(pt)
            # 简化：透刺端点用 + 拆分；组名/别名归一由评分层 canonical 处理
            outb = out_pts
            over = [p for p in outb if p not in cand]
            d["候选越界"] = over
            io.open(rpath, "w", encoding="utf-8", newline="\n").write(
                json.dumps(d, ensure_ascii=False, indent=2) + "\n")
            print("  [armc] %s %s -> %s (越界 %d)" % (shard, c, d.get("status", "?"),
                                                      len(over)), flush=True)

    threads = []
    for shard, ids in plan["shards"].items():
        t = threading.Thread(target=run_shard, args=(shard, ids), daemon=True)
        threads.append(t)
        t.start()
    for t in threads:
        t.join()


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=0, help="bundle kN（0=全部 1..5）")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    ks = [a.k] if a.k else list(range(1, 6))
    for k in ks:
        out_dir = os.path.join(HERE, "runs_armcv_k%d" % k)
        run_bundle_armc(k, out_dir, a.limit)
        print("== armc bundle k%d done ==" % k, flush=True)


if __name__ == "__main__":
    main()
