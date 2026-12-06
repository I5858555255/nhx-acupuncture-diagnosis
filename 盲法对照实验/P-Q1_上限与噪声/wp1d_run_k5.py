#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP1 Arm-0 K=5 噪声批执行器（v20.2 基线，A-1 口径，同 PREREG_WP1d_Arm0）。

- 每个 batch（k1..k5）＝独立 bundle 目录，逐案 omp 新会话（--no-session）；
- 片内串行保序（R-FU 上游依赖同片先前案），5 个 batch 之间互不依赖；
- 断点续跑：runs/<case>.json 已有合法 OK 则跳过；
- 单案超时 1500s；失败重试 1 次；再失败记 SKIPPED（如实登记）。

用法：
  python wp1d_run_k5.py                # 全部 5 个 batch 串行
  python wp1d_run_k5.py --batch k3     # 只跑 k3
  python wp1d_run_k5.py --limit 1      # 每 batch 只跑前 1 案（pilot）
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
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
assert ROOT, "未定位仓库根"
BUNDLES = os.path.join(HERE, "bundles")
OMP = r"C:\Users\ZHANG\AppData\Local\omp\omp.exe"
MODEL = "agnes-3.0-flash"
TIMEOUT = 1500


def parse_model_output(raw, case_id):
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
    t0 = time.time()
    try:
        p = subprocess.run(
            [OMP, "-p", "--model", MODEL, "--no-session", "--no-skills",
             "--no-rules", "--cwd", bundle_dir],
            input=prompt_text.encode("utf-8"),
            capture_output=True, timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        print("    [timeout] %.0fs" % (time.time() - t0), flush=True)
        return None
    out = p.stdout.decode("utf-8", errors="replace")
    return out


def run_batch(batch, limit=0):
    """片内串行（R-FU 上游依赖），5 片并行（PREREG §3：片间无上游依赖）。"""
    import threading
    bundle = os.path.join(BUNDLES, "wp1_bundle_" + batch)
    prompts = os.path.join(bundle, "prompts")
    runs = os.path.join(bundle, "runs")
    os.makedirs(runs, exist_ok=True)
    plan = json.load(io.open(os.path.join(bundle, "run_plan.json"), encoding="utf-8"))
    idx = json.load(io.open(os.path.join(bundle, "cases", "_index.json"), encoding="utf-8"))
    t_batch = time.time()
    counters = {"ok": 0, "skip": 0, "skipped": 0, "done": 0}
    lock = threading.Lock()

    def run_shard(shard, ids):
        order = [(shard, idx["cases"][c]["order_in_shard"], c) for c in ids]
        if limit:
            order = order[:limit]
        for shard, n, c in order:
            rpath = os.path.join(runs, "%s.json" % c)
            if os.path.exists(rpath):
                try:
                    d = json.load(io.open(rpath, encoding="utf-8"))
                    if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                        with lock:
                            counters["done"] += 1
                        print("  [%s] [skip] %s" % (batch, c), flush=True)
                        continue
                except Exception:
                    pass
            pf = os.path.join(prompts, "%s_%02d_%s.txt" % (shard, n, c))
            prompt = io.open(pf, encoding="utf-8").read()
            d = None
            for attempt in (1, 2):
                raw = run_omp_once(prompt, bundle)
                d = parse_model_output(raw, c)
                if d is None:
                    print("  [%s] [retry] %s attempt%d" % (batch, c, attempt), flush=True)
            if d is None:
                d = {"case_id": c, "shard": shard, "status": "SKIPPED",
                     "reason": "omp 输出无法解析为 JSON（已重试 1 次）",
                     "model": MODEL, "timestamp": datetime.now(timezone.utc).isoformat()}
                with lock:
                    counters["skipped"] += 1
            else:
                d["model"] = d.get("model") or MODEL
                d["timestamp"] = d.get("timestamp") or datetime.now(timezone.utc).isoformat()
                if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                    with lock:
                        counters["ok"] += 1
                else:
                    with lock:
                        counters["skipped"] += 1
            io.open(rpath, "w", encoding="utf-8", newline="\n").write(
                json.dumps(d, ensure_ascii=False, indent=2) + "\n")
            print("  [%s] %s %s -> %s" % (batch, shard, c, d.get("status", "?")), flush=True)

    threads = []
    for shard, ids in plan["shards"].items():
        t = threading.Thread(target=run_shard, args=(shard, ids), daemon=True)
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    print("== batch %s done: skip已有=%d OK=%d SKIPPED=%d 用时 %.1f min =="
          % (batch, counters["done"], counters["ok"], counters["skipped"],
             (time.time() - t_batch) / 60), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", default="")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    batches = [a.batch] if a.batch else ["k%d" % i for i in range(1, 6)]
    for b in batches:
        run_batch(b, a.limit)


if __name__ == "__main__":
    main()
