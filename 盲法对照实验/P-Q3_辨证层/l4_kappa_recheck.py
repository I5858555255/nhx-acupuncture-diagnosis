#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP3 κ 门槛复查（PREREG_WP3_L4 §1.6 允许的唯一一次重跑）。

第一轮 κ（runs_kappa/r1）：表里 0.0196 / 寒热 0.5699 / 虚实 0.5683 —— 全部 < 0.8。
本脚本：对同一 40 案样本做第二次独立 LLM 编码（r2），κ(enc1, r2) 仍 < 0.8
→ 该维 L4 一致率 NOT_RUN（词表编码协议歧义，如实登记，不强行出数）。
"""
import io
import json
import os
import re
import subprocess
import sys
import random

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
from l4_encoder import encode_diagnosis, cohens_kappa  # noqa: E402

DIAG = json.load(io.open(os.path.join(HERE, "_诊断字段提取.json"), encoding="utf-8"))
DIAG_MAP = {d["case_id"]: d for d in DIAG}

KAP = """你是中医编码员。把以下【诊断文本】按固定词表编码为 JSON。只输出 JSON，无其他文字。
维度：表里(表/里/mixed/unspecified)、寒热(寒/热/mixed/unspecified)、虚实(虚/实/mixed/unspecified)、
脏腑(肝/心/脾/肺/肾/胆/胃/大肠/小肠/膀胱/三焦/心包 列表)、六经(太阳/阳明/少阳/太阴/少阴/厥阴 列表)、
水/痰/瘀(布尔)。否定词（非/不/無/未 紧邻阳性词）翻负；阴阳性词同现记 mixed；无词记 unspecified。
【诊断文本】
{text}
输出：{{"case_id":"{cid}","表里":"","寒热":"","虚实":"",
"脏腑":[],"六经":[],"水":false,"痰":false,"瘀":false}}
"""


def same_sample():
    rng = random.Random(20261207)
    have = [c for c, d in DIAG_MAP.items() if d["has"]]
    by_diag = {}
    for c in have:
        by_diag.setdefault(DIAG_MAP[c]["诊断"][:6] or "（空）", []).append(c)
    sample = []
    for k, v in sorted(by_diag.items()):
        take = max(1, round(len(v) * 40 / len(have))) if len(v) > 1 else len(v)
        sample += rng.sample(v, min(take, len(v)))
    return sorted(set(sample))[:40]


def main():
    sample = same_sample()
    enc1 = {c: encode_diagnosis(DIAG_MAP[c]["诊断"]) for c in sample}
    llm_dir = os.path.join(HERE, "runs_kappa_r2")
    os.makedirs(llm_dir, exist_ok=True)
    for c in sample:
        rpath = os.path.join(llm_dir, "%s.json" % c)
        if os.path.exists(rpath):
            continue
        prompt = KAP.format(text=DIAG_MAP[c]["诊断"], cid=c)
        d = None
        for att in (1, 2):
            try:
                p = subprocess.run([OMP, "-p", "--model", MODEL, "--no-session",
                                    "--no-skills", "--no-rules"],
                                   input=prompt.encode("utf-8"), cwd=HERE,
                                   capture_output=True, timeout=TIMEOUT)
                raw = p.stdout.decode("utf-8", errors="replace")
            except subprocess.TimeoutExpired:
                raw = ""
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
                d = None
            if d:
                break
        io.open(rpath, "w", encoding="utf-8", newline="\n").write(
            json.dumps(d or {"case_id": c, "status": "SKIPPED"}, ensure_ascii=False) + "\n")
        print("[kappa r2] %s %s" % (c, "ok" if d else "SKIP"), flush=True)
    out = {}
    for dim in ("表里", "寒热", "虚实"):
        a1 = [enc1[c][dim] for c in sample]
        a2 = []
        for c in sample:
            d2 = json.load(io.open(os.path.join(llm_dir, "%s.json" % c), encoding="utf-8"))
            a2.append(str(d2.get(dim, "unspecified")).lower())
        k_ = cohens_kappa(a1, a2)
        out[dim] = {"kappa_r2": k_, "pass_0.8": (k_ or 0) >= 0.8}
    json.dump(out, io.open(os.path.join(HERE, "kappa_report_r2.json"), "w",
                           encoding="utf-8"), ensure_ascii=False, indent=1)
    verdict = {d: ("PASS" if v["pass_0.8"] else "NOT_RUN") for d, v in out.items()}
    print("κ r2:", {d: out[d]["kappa_r2"] for d in out})
    print("verdict:", verdict)


if __name__ == "__main__":
    main()
