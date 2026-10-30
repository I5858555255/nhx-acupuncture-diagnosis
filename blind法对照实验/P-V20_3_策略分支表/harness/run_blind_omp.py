#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""v20.3 盲法批量执行器：逐案调用 omp（--no-session 新会话），输出存 runs/<case>.json。

- 片内按 run_plan.json 顺序执行（R-FU 上游：复诊案把同片先前案的"主穴"填入 prompt 的上游字段）；
- 每案 omp 调用：cwd = bundle 目录；输入 = prompt 文件全文（stdin 管道，避免命令行长度限制）；
- 输出解析：剥 ```json 围栏 → json.loads；失败重试 1 次；再失败记 SKIPPED。
- 断点续跑：runs/ 已有合法 OK 文件的案跳过。

用法：
  python run_blind_omp.py [--bundle <dir>] [--limit N]
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

OMP = r"C:\Users\ZHANG\AppData\Local\omp\omp.exe"
MODEL = "agnes-3.0-flash"
TIMEOUT = 1500  # 单案秒上限（实测单案 10–25 分钟，含 86 案逐案独立调用）


def parse_model_output(raw, case_id):
    """剥围栏，取 JSON 对象；返回 dict 或 None。"""
    if not raw:
        return None
    s = raw.strip()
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
    if not isinstance(d, dict):
        return None
    d.setdefault("case_id", case_id)
    return d


def run_omp_once(prompt_text, bundle_dir):
    """单次 omp -p 调用，返回 stdout 文本（失败返回 None）。"""
    try:
        p = subprocess.run(
            [OMP, "-p", "--model", MODEL, "--no-session", "--no-skills", "--no-rules"],
            input=prompt_text.encode("utf-8"),
            cwd=bundle_dir,
            capture_output=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return None
    out = p.stdout.decode("utf-8", errors="replace")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=None, help="bundle 目录（默认自动）")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 案（自检用）")
    a = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    if a.bundle:
        bundle = a.bundle
    else:
        root = os.path.dirname(os.path.dirname(os.path.dirname(here)))
        bundle = os.path.join(root, "_blind_bundle_out", "blind_v20_2_baseline_bundle")
    prompts = os.path.join(bundle, "prompts")
    runs = os.path.join(bundle, "runs")
    os.makedirs(runs, exist_ok=True)
    print("bundle = %s" % bundle, flush=True)

    plan = json.load(io.open(os.path.join(bundle, "run_plan.json"), encoding="utf-8"))
    idx = json.load(io.open(os.path.join(bundle, "cases", "_index.json"), encoding="utf-8"))
    order = []
    for shard, ids in plan["shards"].items():
        for c in ids:
            order.append((shard, idx["cases"][c]["order_in_shard"], c))
    print("shards = %s" % {k: len(v) for k, v in plan["shards"].items()}, flush=True)
    if a.limit:
        order = order[:a.limit]
    print("本轮执行 %d 案" % len(order), flush=True)

    done = ok = skip_new = fail = 0
    for shard, n, c in order:
        rpath = os.path.join(runs, "%s.json" % c)
        if os.path.exists(rpath):
            try:
                d = json.load(io.open(rpath, encoding="utf-8"))
                if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                    done += 1
                    print("  [skip-已有] %s" % c, flush=True)
                    continue
            except Exception:
                pass
        pf = os.path.join(prompts, "%s_%02d_%s.txt" % (shard, n, c))
        prompt = io.open(pf, encoding="utf-8").read()
        raw = run_omp_once(prompt, bundle)
        d = parse_model_output(raw, c)
        if d is None:
            print("  [retry] %s 首次解析失败" % c, flush=True)
            raw = run_omp_once(prompt, bundle)
            d = parse_model_output(raw, c)
        if d is None:
            d = {"case_id": c, "shard": shard, "status": "SKIPPED",
                 "reason": "omp 输出无法解析为 JSON（已重试 1 次）",
                 "model": MODEL,
                 "timestamp": datetime.now(timezone.utc).isoformat()}
            skip_new += 1
        else:
            d["model"] = d.get("model") or MODEL
            d["timestamp"] = d.get("timestamp") or datetime.now(timezone.utc).isoformat()
            if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                ok += 1
            else:
                skip_new += 1
        io.open(rpath, "w", encoding="utf-8", newline="\n").write(
            json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        print("  [%d/%d] %s -> %s" % (done + ok + skip_new + fail + 1, len(order),
                                       c, d.get("status", "?")), flush=True)
    print("== 完成：已存在 %d / 本轮 OK %d / SKIPPED %d ==" % (done, ok, skip_new), flush=True)


if __name__ == "__main__":
    main()
