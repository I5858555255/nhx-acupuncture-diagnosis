#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""L4 全量执行（94 次定案调用分 5 片并行 + κ 40 案 + 评分），断点续跑。

用法：python l4_run_parallel.py            # 全部（case 并行 → kappa → score）
      python l4_run_parallel.py --case-only
"""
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
assert ROOT
OMP = r"C:\Users\ZHANG\AppData\Local\omp\omp.exe"
MODEL = "agnes-3.0-flash"
TIMEOUT = 1500

sys.path.insert(0, HERE)
from l4_encoder import encode_diagnosis, scrub, micro_f1, cohens_kappa  # noqa: E402
import l4_run  # 复用 PROMPT_SKELETON / HERB / DIAG_MAP / load_sym / run_omp / parse_out  # noqa: E402

CASE_DIR = os.path.join(HERE, "runs_l4")
os.makedirs(CASE_DIR, exist_ok=True)


def run_case_shard(shard, cids, out_log):
    import threading
    lock = threading.Lock()
    for cid in cids:
        for v in ("scrub", "raw"):
            rpath = os.path.join(CASE_DIR, "%s_%s.json" % (cid, v))
            if os.path.exists(rpath):
                try:
                    d = json.load(io.open(rpath, encoding="utf-8"))
                    if d.get("status") == "OK" and d.get("辨证"):
                        with lock:
                            print("  [%s] [skip] %s %s" % (shard, cid, v), flush=True)
                        continue
                except Exception:
                    pass
            prompt = l4_run.PROMPT_SKELETON.format(symptoms=l4_run.load_sym(cid, v),
                                                     guide5=l4_run.SEC5, cid=cid, variant=v)
            d = None
            for att in (1, 2):
                try:
                    raw = l4_run.run_omp(prompt, HERE)
                except subprocess.TimeoutExpired:
                    raw = ""
                d = l4_run.parse_out(raw, cid, v)
                if d:
                    break
            if d is None:
                d = {"case_id": cid, "variant": v, "status": "SKIPPED",
                     "reason": "解析失败（已重试 1 次）",
                     "timestamp": datetime.now(timezone.utc).isoformat()}
            io.open(rpath, "w", encoding="utf-8", newline="\n").write(
                json.dumps(d, ensure_ascii=False, indent=2) + "\n")
            with lock:
                print("  [%s] %s %s -> %s" % (shard, cid, v, d.get("status")), flush=True)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-only", action="store_true")
    a = ap.parse_args()

    # case 步：47 案分 5 片并行（片内 2 variant 串行）
    herb = l4_run.HERB
    shards = [herb[i::5] for i in range(5)]
    import threading
    threads = []
    for i, sh in enumerate(shards):
        t = threading.Thread(target=run_case_shard, args=("L4S%d" % (i + 1), sh, None),
                             daemon=True)
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    ok = sum(1 for f in os.listdir(CASE_DIR) if f.endswith(".json")
             and json.load(io.open(os.path.join(CASE_DIR, f), encoding="utf-8")).get("status") == "OK")
    print("== L4 case done: %d/94 OK ==" % ok, flush=True)
    if a.case_only:
        return

    # kappa 步（40 案，PREREG §1.6；确定性抽案 seed=20261207 同 l4_run）
    import random
    rng = random.Random(20261207)
    DIAG_MAP = l4_run.DIAG_MAP
    have = [c for c, d in DIAG_MAP.items() if d["has"]]
    by_diag = {}
    for c in have:
        by_diag.setdefault(DIAG_MAP[c]["诊断"][:6] or "（空）", []).append(c)
    sample = []
    for k, v in sorted(by_diag.items()):
        take = max(1, round(len(v) * 40 / len(have))) if len(v) > 1 else len(v)
        sample += rng.sample(v, min(take, len(v)))
    sample = sorted(set(sample))[:40]
    enc1 = {c: encode_diagnosis(DIAG_MAP[c]["诊断"]) for c in sample}
    llm_dir = os.path.join(HERE, "runs_kappa")
    os.makedirs(llm_dir, exist_ok=True)
    KAPPROMPT = l4_run.KAPPROMPT if hasattr(l4_run, "KAPPROMPT") else None
    # KAPPROMPT 定义在 l4_run.py main 内；此处内联同骨架（PREREG §1.6 冻结文案）
    KAP = """你是中医编码员。把以下【诊断文本】按固定词表编码为 JSON。只输出 JSON，无其他文字。
维度：表里(表/里/mixed/unspecified)、寒热(寒/热/mixed/unspecified)、虚实(虚/实/mixed/unspecified)、
脏腑(肝/心/脾/肺/肾/胆/胃/大肠/小肠/膀胱/三焦/心包 列表)、六经(太阳/阳明/少阳/太阴/少阴/厥阴 列表)、
水/痰/瘀(布尔)。否定词（非/不/無/未 紧邻阳性词）翻负；阴阳性词同现记 mixed；无词记 unspecified。
【诊断文本】
{text}
输出：{{"case_id":"{cid}","表里":"","寒热":"","虚实":"",
"脏腑":[],"六经":[],"水":false,"痰":false,"瘀":false}}
"""
    for c in sample:
        rpath = os.path.join(llm_dir, "%s.json" % c)
        if os.path.exists(rpath):
            continue
        prompt = KAP.format(text=DIAG_MAP[c]["诊断"], cid=c)
        d = None
        for att in (1, 2):
            try:
                raw = l4_run.run_omp(prompt, HERE)
            except subprocess.TimeoutExpired:
                raw = ""
            s2 = raw.strip()
            m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s2, re.S)
            if m:
                s2 = m.group(1)
            else:
                i2, j2 = s2.find("{"), s2.rfind("}")
                if i2 >= 0 and j2 > i2:
                    s2 = s2[i2:j2 + 1]
            try:
                d = json.loads(s2)
            except Exception:
                d = None
            if d:
                break
        io.open(rpath, "w", encoding="utf-8", newline="\n").write(
            json.dumps(d or {"case_id": c, "status": "SKIPPED"}, ensure_ascii=False) + "\n")
        print("[kappa] %s %s" % (c, "ok" if d else "SKIP"), flush=True)
    kappa = {}
    for dim in ("表里", "寒热", "虚实"):
        a1, a2 = [], []
        for c in sample:
            e1 = enc1[c][dim]
            e2f = os.path.join(llm_dir, "%s.json" % c)
            e2d = json.load(io.open(e2f, encoding="utf-8")) if os.path.exists(e2f) else {}
            e2 = str(e2d.get(dim, "unspecified")).lower()
            a1.append(e1)
            a2.append(e2)
        k_ = cohens_kappa(a1, a2)
        kappa[dim] = {"kappa": k_, "n": len(sample),
                      "pass_0.8": (k_ or 0) >= 0.8, "enc1_vals": a1, "enc2_vals": a2}
    json.dump(kappa, io.open(os.path.join(HERE, "kappa_report.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=1)
    print("kappa:", {k2: v["kappa"] for k2, v in kappa.items()})

    # score 步（l4_run 的 score 逻辑内联调用）
    import subprocess as sp
    sp.run([sys.executable, os.path.join(HERE, "l4_run.py"), "--step", "score"],
           check=True)


if __name__ == "__main__":
    main()
