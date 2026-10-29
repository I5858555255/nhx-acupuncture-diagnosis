#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建 v20.3（策略分支条件表）盲法重跑交付包。

与 v19 harness（blind_v19_harness/）同构，差异：
  - 技能版本标签 = v20.3（复制**现行** doubao-acupuncture-diagnosis 目录，含 v20.3 条文）
  - prompt 模板 = prompt_template_v20_3.md
  - 输出到 _blind_bundle_out/blind_v20_3_bundle/
纪律同 v19：产出**不含** gold 穴、不含处方、不含任何历史预测。

用法：
  python build_harness.py [--out <dir>]
"""
import argparse
import hashlib
import io
import json
import os
import pickle
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # nhx-acupuncture-diagnosis
EXP = None
for _n in sorted(os.listdir(ROOT)):
    if os.path.isfile(os.path.join(ROOT, _n, "benchmark_v2", "canonical_scorer.py")):
        EXP = os.path.join(ROOT, _n)
        break
assert EXP, "未找到 benchmark_v2/canonical_scorer.py 所在实验根"
BENCH = os.path.join(EXP, "benchmark_v2")
SD = os.path.join(EXP, "sf10_阶段C", "symptoms_v2")
SKILL_DIR = os.path.join(ROOT, "doubao-acupuncture-diagnosis")
RULE = os.path.join(ROOT, "blind法对照实验", "P-N_开放重提炼", "PN_followup_rule.json")

SKIP_KEYS = {"case_id", "doc", "block"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def render_field(k, v):
    out = []
    if isinstance(v, dict):
        frag = str(v.get("片段", "") or "")
        unit = str(v.get("单位", "") or "")
        if frag.strip():
            out.append(frag.rstrip())
        if unit.strip():
            out.append("（定位/依据：%s）" % unit.strip())
    elif isinstance(v, list):
        if v:
            out.append("；".join(str(x) for x in v))
    else:
        s = str(v or "")
        if s.strip():
            out.append(s.rstrip())
    if not out:
        out.append("（原文未记录）")
    return "\n".join(out)


def render_case(cid):
    d = json.load(io.open(os.path.join(SD, "%s_symptoms_v2.json" % cid), encoding="utf-8"))
    lines = ["# 就诊记录 %s" % cid, ""]
    lines.append("> 说明：以下为本案**全部可用输入**。未出现的字段即原文未记录，不得补猜。")
    lines.append("")
    for k, v in d.items():
        if k in SKIP_KEYS:
            continue
        lines.append("## %s" % k)
        lines.append(render_field(k, v))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "_blind_bundle_out"))
    a = ap.parse_args()

    gold = pickle.load(open(os.path.join(BENCH, "_gold_results93v2.pkl"), "rb"))
    SC = [c for c in gold["case_ids"] if len(gold["results"][c]["gold_members"]) > 0]
    for c in SC:
        assert os.path.exists(os.path.join(SD, "%s_symptoms_v2.json" % c)), c
    assert len(SC) == 86, len(SC)

    rule = json.load(io.open(RULE, encoding="utf-8"))
    chains = rule["患者分组(仅多案组)"]
    chain_of, prev_of = {}, {}
    for g, ids in chains.items():
        ids = sorted(ids, key=lambda x: (int(x.split("_")[1]), x))
        for i, c in enumerate(ids):
            chain_of[c] = g
            prev_of[c] = ids[i - 1] if i else None

    chains_sorted = {g: sorted(ids, key=lambda x: (int(x.split("_")[1]), x))
                     for g, ids in chains.items()}
    base = [("S1", ["66"]), ("S2", ["198", "216"]), ("S3", ["146", "156"])]
    shards, used = [], set()
    for name, groups in base:
        ids = [c for g in groups for c in chains_sorted[g]]
        used |= set(ids)
        shards.append([name, ids])
    rest = [c for c in sorted(SC, key=lambda x: (int(x.split("_")[1]), x)) if c not in used]
    TARGET = 17
    for sh in shards:
        while len(sh[1]) < TARGET and rest:
            sh[1].append(rest.pop(0))
    half = (len(rest) + 1) // 2
    shards.append(["S4", rest[:half]])
    shards.append(["S5", rest[half:]])
    assert sum(len(v) for _, v in shards) == 86

    bundle = os.path.join(a.out, "blind_v20_3_bundle")
    if os.path.isdir(bundle):
        shutil.rmtree(bundle)
    for sub in ("cases", "prompts", "skill", "runs"):
        os.makedirs(os.path.join(bundle, sub), exist_ok=True)

    skill_dst = os.path.join(bundle, "skill", "doubao-acupuncture-diagnosis")
    shutil.copytree(SKILL_DIR, skill_dst)

    # ---- 技能版本自检：必须含 v20.3 标记 ----
    sk = io.open(os.path.join(skill_dst, "SKILL.md"), encoding="utf-8").read()
    assert "v20.3" in sk and "策略分支条件表" in sk, "技能副本未含 v20.3 条文，请检查 SKILL.md"

    index = {"arm": "A-1", "skill_version": "v20.3", "total": 86, "cases": {}}
    order = []
    for name, ids in shards:
        for n, c in enumerate(ids, 1):
            text = render_case(c)
            io.open(os.path.join(bundle, "cases", "%s.md" % c), "w",
                    encoding="utf-8", newline="\n").write(text)
            index["cases"][c] = {"shard": name, "order_in_shard": n,
                                 "chain": chain_of.get(c), "prev_case": prev_of.get(c)}
            order.append((name, n, c))
    io.open(os.path.join(bundle, "cases", "_index.json"), "w",
            encoding="utf-8", newline="\n").write(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n")

    def _shard_map(order, shard_names):
        m = {s: [] for s in shard_names}
        for name, _n, c in order:
            m[name].append(c)
        return m

    run_plan = {"arm": "A-1", "skill_version": "v20.3",
                "note": "链内必须按 order_in_shard 递增执行；跨片不共享上游。",
                "shards": _shard_map(order, [s for s, _ in shards])}
    io.open(os.path.join(bundle, "run_plan.json"), "w",
            encoding="utf-8", newline="\n").write(
        json.dumps(run_plan, ensure_ascii=False, indent=2) + "\n")

    tpl = io.open(os.path.join(HERE, "prompt_template_v20_3.md"), encoding="utf-8").read()
    for name, n, c in order:
        case_text = io.open(os.path.join(bundle, "cases", "%s.md" % c), encoding="utf-8").read()
        prev = prev_of.get(c)
        body = tpl.replace("{{CASE_ID}}", c)
        body = body.replace("{{SHARD}}", name).replace("{{N}}", str(n))
        body = body.replace("{{PREV_CASE}}", prev or "（无）")
        body = body.replace("{{CASE_TEXT}}", case_text)
        io.open(os.path.join(bundle, "prompts", "%s_%02d_%s.txt" % (name, n, c)), "w",
                encoding="utf-8", newline="\n").write(body)

    # ---- 本目录静态文件复制 ----
    for f in ("PROTOCOL_v20_3.md", "README_执行者须知_v20_3.md"):
        src = os.path.join(HERE, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(bundle, f))

    lines = []
    for r, _, fs in os.walk(bundle):
        for f in sorted(fs):
            p = os.path.join(r, f)
            rel = os.path.relpath(p, bundle).replace("\\", "/")
            if rel.startswith("runs/") or rel == "manifest.sha256":
                continue
            lines.append("%s  %s" % (sha256(p), rel))
    mani = "\n".join(sorted(lines)) + "\n"
    io.open(os.path.join(bundle, "manifest.sha256"), "w", encoding="utf-8", newline="\n").write(mani)

    zpath = os.path.join(a.out, "blind_v20_3_bundle.zip")
    if os.path.exists(zpath):
        os.remove(zpath)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for r, _, fs in os.walk(bundle):
            for f in sorted(fs):
                p = os.path.join(r, f)
                z.write(p, os.path.relpath(p, bundle).replace("\\", "/"))

    msg = ["arm    = A-1",
           "bundle = %s" % bundle,
           "zip    = %s (%.2f MB)" % (zpath, os.path.getsize(zpath) / 1048576.0),
           "cases  = %d（%s）" % (86, "、".join("%s:%d" % (n, len(v)) for n, v in shards)),
           "skill  = %d files（含 v20.3 策略分支条件表，自检通过）"
           % sum(len(fs) for _, _, fs in os.walk(skill_dst)),
           "manifest lines = %d" % len(mani.splitlines())]
    sys.stdout.buffer.write(("\n".join(msg) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
