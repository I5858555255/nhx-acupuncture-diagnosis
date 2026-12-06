#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP3 L4 辨证层执行与评分（PREREG_WP3_L4 §3/§1.6 冻结口径）。

两步：
  A) 技能定案：47 纯中药案 × 2 版（raw/scrub），omp 新会话输出结构化辨证 JSON；
     prompt 只含 症状文件（盲法输入，与选穴调参无关）+ 指南 §5 框架 + 输出契约，
     **不含** 医师诊断字段（L4 gold）与 86 案任何物料（N2）。
  B) 双编码器：L4_encoder（确定性词表）+ LLM 编码器2，对 105 案医师诊断文本编码，
     Cohen κ ≥ 0.8 门槛（任一维 < 0.8 → 重跑 1 次；再不过 → 该维 NOT_RUN）。
指标：三维一致率（阳/阴 二分类，mixed/unspecified 单独登记）＋ 脏腑/六经 micro-F1。
"""
import io
import json
import os
import re
import subprocess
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

import sys
sys.path.insert(0, HERE)
from l4_encoder import encode_diagnosis, scrub, micro_f1, cohens_kappa  # noqa: E402

CSV = os.path.join(ROOT, "盲法对照实验/全集针灸首诊/首诊针灸方案核验清单.csv")
SYMD = os.path.join(ROOT, "盲法对照实验/全集针灸首诊/symptoms")
DIAG = json.load(io.open(os.path.join(HERE, "_诊断字段提取.json"), encoding="utf-8"))
DIAG_MAP = {d["case_id"]: d for d in DIAG}
import csv as _csv
HERB = [r["case_id"] for r in _csv.DictReader(
    io.open(CSV, encoding="utf-8-sig")) if "纯中药" in r["状态"]]
assert len(HERB) == 47, len(HERB)

GUIDE = io.open(os.path.join(ROOT, "doubao-acupuncture-diagnosis/references/诊断与针灸实施指南.md"),
                encoding="utf-8").read()
SEC5 = re.search(r"## 第五篇 辨证框架.*?(?=\n## 第六篇|\Z)", GUIDE, re.S).group(0)

PROMPT_SKELETON = """你是「针灸诊断与实施方案」技能的执行者。本次只做**辨证定案**（9 环节第 4 步），不选穴、不出处方。

## 输入
<CASE>
{symptoms}
</CASE>

## 辨证框架（唯一方法依据，指南 §5 原文）
{guide5}

## 输出（只输出一个 JSON 对象，不要代码围栏、不要 JSON 之外的文字）
{{
  "case_id": "{cid}",
  "variant": "{variant}",
  "status": "OK",
  "辨证": {{
    "表里": "表|里|mixed|unspecified",
    "寒热": "寒|热|mixed|unspecified",
    "虚实": "虚|实|mixed|unspecified",
    "脏腑": ["肝","心","脾","肺","肾","胆","胃","大肠","小肠","膀胱","三焦","心包"],
    "六经": ["太阳","阳明","少阳","太阴","少阴","厥阴"],
    "水": false, "痰": false, "瘀": false,
    "主病经": ""
  }},
  "推理要点": "≤200 字，逐维度给出症状依据"
}}

## 纪律
- 只依据 <CASE> 内文字，不得补猜未记录信息；缺失维度填 "unspecified"。
- 脏腑/六经 只填有症状/四诊指向的标签，宁缺毋滥。
- 无法完成时输出 {{"case_id":"{cid}","variant":"{variant}","status":"SKIPPED","reason":"..."}}。
"""


def load_sym(cid, variant):
    raw = io.open(os.path.join(SYMD, "%s_symptoms.txt" % cid), encoding="utf-8").read()
    return scrub(raw) if variant == "scrub" else raw


def run_omp(prompt, out_dir):
    p = subprocess.run([OMP, "-p", "--model", MODEL, "--no-session", "--no-skills",
                        "--no-rules"], input=prompt.encode("utf-8"),
                       cwd=out_dir, capture_output=True, timeout=TIMEOUT)
    return p.stdout.decode("utf-8", errors="replace")


def parse_out(raw, cid, variant):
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
    d.setdefault("case_id", cid)
    d.setdefault("variant", variant)
    return d


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", choices=["case", "kappa", "score", "all"], default="all")
    ap.add_argument("--batch", type=int, default=0, help="case 步只跑前 N 案（pilot）")
    a = ap.parse_args()
    case_dir = os.path.join(HERE, "runs_l4")
    os.makedirs(case_dir, exist_ok=True)

    if a.step in ("case", "all"):
        tasks = []
        for cid in HERB:
            for v in ("scrub", "raw"):
                tasks.append((cid, v))
        if a.batch:
            tasks = tasks[:a.batch]
        for cid, v in tasks:
            rpath = os.path.join(case_dir, "%s_%s.json" % (cid, v))
            if os.path.exists(rpath):
                try:
                    d = json.load(io.open(rpath, encoding="utf-8"))
                    if d.get("status") == "OK":
                        print("[skip] %s %s" % (cid, v), flush=True)
                        continue
                except Exception:
                    pass
            prompt = PROMPT_SKELETON.format(symptoms=load_sym(cid, v), guide5=SEC5,
                                             cid=cid, variant=v)
            d = None
            for att in (1, 2):
                try:
                    raw = run_omp(prompt, HERE)
                except subprocess.TimeoutExpired:
                    raw = ""
                d = parse_out(raw, cid, v)
                if d:
                    break
            if d is None:
                d = {"case_id": cid, "variant": v, "status": "SKIPPED",
                     "reason": "解析失败（已重试 1 次）",
                     "timestamp": datetime.now(timezone.utc).isoformat()}
            io.open(rpath, "w", encoding="utf-8", newline="\n").write(
                json.dumps(d, ensure_ascii=False, indent=2) + "\n")
            print("[%s] %s %s -> %s" % (cid, v, cid, v, d.get("status")), flush=True)

    if a.step in ("kappa", "all"):
        # 双编码器一致性：40 案分层抽检（PREREG §1.6）
        import random
        rng = random.Random(20261207)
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
        KAPPROMPT = """你是中医编码员。把以下【诊断文本】按固定词表编码为 JSON。只输出 JSON，无其他文字。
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
            prompt = KAPPROMPT.format(text=DIAG_MAP[c]["诊断"], cid=c)
            d = None
            for att in (1, 2):
                try:
                    raw = run_omp(prompt, HERE)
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
            print("[kappa] %s %s" % (c, "ok" if d else "SKIP"), flush=True)
        # κ 计算
        kappa = {}
        for dim, pos, neg in (("表里", "表", "里"), ("寒热", "寒", "热"), ("虚实", "虚", "实")):
            a1, a2 = [], []
            for c in sample:
                e1 = enc1[c][dim]
                e2f = os.path.join(llm_dir, "%s.json" % c)
                e2d = json.load(io.open(e2f, encoding="utf-8")) if os.path.exists(e2f) else {}
                e2 = str(e2d.get(dim, "unspecified")).lower()
                a1.append(e1 if e1 != "unspecified" else "unspecified")
                a2.append(e2)
            kappa[dim] = {"kappa": cohens_kappa(a1, a2), "n": len(sample),
                          "pass_0.8": (cohens_kappa(a1, a2) or 0) >= 0.8,
                          "enc1_vals": a1, "enc2_vals": a2}
        json.dump(kappa, io.open(os.path.join(HERE, "kappa_report.json"), "w",
                                 encoding="utf-8"), ensure_ascii=False, indent=1)
        print("kappa:", {k: v["kappa"] for k, v in kappa.items()})

    if a.step in ("score", "all"):
        # 技能定案 vs 医师诊断编码（同一确定性编码器），primary=47 纯中药案
        results = []
        for cid in HERB:
            gold_text = DIAG_MAP.get(cid, {}).get("诊断", "")
            if not gold_text:
                results.append({"case_id": cid, "status": "NOT_RUN/无诊断gold"})
                continue
            g = encode_diagnosis(gold_text)
            row = {"case_id": cid, "gold": g, "per_variant": {}}
            for v in ("scrub", "raw"):
                rpath = os.path.join(case_dir, "%s_%s.json" % (cid, v))
                if not os.path.exists(rpath):
                    row["per_variant"][v] = "NOT_RUN"
                    continue
                d = json.load(io.open(rpath, encoding="utf-8"))
                if d.get("status") != "OK" or not d.get("辨证"):
                    row["per_variant"][v] = "SKIPPED"
                    continue
                b = d["辨证"]
                pred = {"表里": str(b.get("表里", "unspecified")).lower(),
                        "寒热": str(b.get("寒热", "unspecified")).lower(),
                        "虚实": str(b.get("虚实", "unspecified")).lower(),
                        "脏腑": [x for x in b.get("脏腑", [])],
                        "六经": [x for x in b.get("六经", [])],
                        "水痰瘀": {k: bool(b.get(k, False)) for k in ("水", "痰", "瘀")}}
                gv, pv = g["水痰瘀"], pred["水痰瘀"]
                row["per_variant"][v] = {
                    "pred_encoded": pred,
                    "dim_agree": {
                        dim: (g[dim] == pred[dim]
                              if g[dim] in ("表", "里", "寒", "热", "虚", "实")
                              and pred[dim] in ("表", "里", "寒", "热", "虚", "实")
                              else None)
                        for dim in ("表里", "寒热", "虚实")},
                    "zangfu": g["脏腑"], "pred_zangfu": pred["脏腑"],
                    "liujing": g["六经"], "pred_liujing": pred["六经"],
                    "shuitanyu_gold": gv, "shuitanyu_pred": pred["水痰瘀"],
                }
            results.append(row)
        # 汇总（scrub 主结论）
        def summarize(var):
            agree = {d: [0, 0] for d in ("表里", "寒热", "虚实")}  # [一致, 可判]
            zf_gold, zf_pred, lj_gold, lj_pred, sly_gold, sly_pred = [], [], [], [], [], []
            for row in results:
                pv = row.get("per_variant", {}).get(var)
                if not isinstance(pv, dict):
                    continue
                for d in ("表里", "寒热", "虚实"):
                    v = pv["dim_agree"][d]
                    if v is not None:
                        agree[d][1] += 1
                        if v:
                            agree[d][0] += 1
                zf_gold.append(frozenset(row["gold"]["脏腑"]))
                zf_pred.append(frozenset(pv["pred_zangfu"]))
                lj_gold.append(frozenset(row["gold"]["六经"]))
                lj_pred.append(frozenset(pv["pred_liujing"]))
                sly_gold.append(frozenset(k for k, b_ in row["gold"]["水痰瘀"].items() if b_))
                sly_pred.append(frozenset(k for k, b_ in pv["shuitanyu_pred"].items() if b_))
            out = {"variant": var,
                   "dim_agree_rate": {d: (round(a / b, 4) if b else None)
                                       for d, (a, b) in agree.items() if b},
                   "n_scored": len(zf_pred)}
            out["zangfu_micro_f1"] = micro_f1(zf_gold, zf_pred)
            out["liujing_micro_f1"] = micro_f1(lj_gold, lj_pred)
            out["shuitanyu_micro_f1"] = micro_f1(sly_gold, sly_pred)
            return out
        out = {"primary_s47": {"scrub": summarize("scrub"), "raw": summarize("raw")},
               "note": "secondary 84 案（dev）同法可跑；本次 primary 先行（PREREG §3）"}
        json.dump(out, io.open(os.path.join(HERE, "l4_results.json"), "w",
                               encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps(out, ensure_ascii=False, indent=1)[:800])


if __name__ == "__main__":
    main()
