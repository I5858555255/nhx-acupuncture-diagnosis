#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建 v20.4（否决型分支闸门表）盲法交付包。

与 v20.3 harness 同构：
  - 技能副本 = 现行 doubao-acupuncture-diagnosis（含 ★ v20.4·分支闸门否决表）
  - prompt = v20.3 模板，技能版本行改写为 v20.4，自检关键字改「★ v20.4·分支闸门否决表」
  - 「分支选择」输出字段沿用（登记执行纪律，不入 F1）
  - 分片顺序/链内保序/上游语义与 v20.3、v20.2 基线批完全一致
  - 输出 _blind_bundle_out/blind_v20_4_bundle/

用法：
  python build_harness_v20_4.py [--out <dir>]
"""
import argparse
import hashlib
import io
import json
import os
import pickle
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(10):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT, "未定位到 nhx 仓库根"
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
BUNDLE_NAME = "blind_v20_4_bundle"
SKILL_VERSION = "v20.4"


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


def patch_prompt_v20_4(template):
    """v20.3 模板 → v20.4：技能版本行 + 自检关键字；保留「分支选择」字段。"""
    t = template
    t = t.replace(
        "技能版本＝**v20.3**（含「★ v20.3·策略分支条件表」12 条分支判据：多路径策略必须按当次症状选 1 条并写明教程行号依据）",
        "技能版本＝**v20.4**（含「★ v20.4·分支闸门否决表」8 道否决闸门：缺信号则不得出/不得扩展，只设闸门不指路；定案前逐道自检并登记「闸门自检」结果）",
    )
    return t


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

    bundle = os.path.join(a.out, BUNDLE_NAME)
    if os.path.isdir(bundle):
        shutil.rmtree(bundle)
    for sub in ("cases", "prompts", "skill", "runs"):
        os.makedirs(os.path.join(bundle, sub), exist_ok=True)

    skill_dst = os.path.join(bundle, "skill", "doubao-acupuncture-diagnosis")
    shutil.copytree(SKILL_DIR, skill_dst)

    # ---- 技能自检：必须含 v20.4 否决表，不得含 v20.3 命令式表体 ----
    sk = io.open(os.path.join(skill_dst, "SKILL.md"), encoding="utf-8").read()
    assert "★ v20.4·分支闸门否决表" in sk, "技能副本未含 v20.4 条文"
    assert "★ v20.3·策略分支条件表" not in sk.split("M2-16·R1")[1], \
        "M2-16 之后的条文区仍含 v20.3 表体"
    assert "v20.2" in sk, "技能副本未含 v20.2 标记"

    index = {"arm": "A-1", "skill_version": SKILL_VERSION, "total": 86, "cases": {}}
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

    run_plan = {"arm": "A-1", "skill_version": SKILL_VERSION,
                "note": "链内必须按 order_in_shard 递增执行；跨片不共享上游。",
                "shards": _shard_map(order, [s for s, _ in shards])}
    io.open(os.path.join(bundle, "run_plan.json"), "w",
            encoding="utf-8", newline="\n").write(
        json.dumps(run_plan, ensure_ascii=False, indent=2) + "\n")

    tpl = patch_prompt_v20_4(io.open(os.path.join(HERE, "prompt_template_v20_3.md"),
                                     encoding="utf-8").read())
    io.open(os.path.join(bundle, "prompt_template_v20_4.md"), "w",
            encoding="utf-8", newline="\n").write(tpl)
    for name, n, c in order:
        case_text = io.open(os.path.join(bundle, "cases", "%s.md" % c), encoding="utf-8").read()
        prev = prev_of.get(c)
        body = tpl.replace("{{CASE_ID}}", c)
        body = body.replace("{{SHARD}}", name).replace("{{N}}", str(n))
        body = body.replace("{{PREV_CASE}}", prev or "（无）")
        body = body.replace("{{CASE_TEXT}}", case_text)
        io.open(os.path.join(bundle, "prompts", "%s_%02d_%s.txt" % (name, n, c)), "w",
                encoding="utf-8", newline="\n").write(body)

    for f in ("PROTOCOL_v20_3.md", "README_执行者须知_v20_3.md"):
        src = os.path.join(HERE, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(bundle, f))
    note = ("# v20.4 盲法包说明\n\n"
            "本包与 blind_v20_3_bundle、blind_v20_2_baseline_bundle 同分片、同链内保序、"
            "同 7 条硬规则；唯一差异＝技能条文含「★ v20.4·分支闸门否决表」8 道否决闸门"
            "（只设闸不指路）。\n"
            "对照基线（同 agnes-3.0-flash 档）：v20.2 基线批 F1=0.5780、v20.3 批 0.5440。\n"
            "§33：不得回调规则后重测同批；结论仅登记。\n")
    io.open(os.path.join(bundle, "BUNDLE_NOTE.md"), "w",
            encoding="utf-8", newline="\n").write(note)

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

    zpath = os.path.join(a.out, BUNDLE_NAME + ".zip")
    if os.path.exists(zpath):
        os.remove(zpath)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for r, _, fs in os.walk(bundle):
            for f in sorted(fs):
                p = os.path.join(r, f)
                z.write(p, os.path.relpath(p, bundle).replace("\\", "/"))

    msg = ["arm     = A-1（分片顺序与 v20.3/基线批一致）",
           "bundle  = %s" % bundle,
           "zip     = %s (%.2f MB)" % (zpath, os.path.getsize(zpath) / 1048576.0),
           "cases   = %d（%s）" % (86, "、".join("%s:%d" % (n, len(v)) for n, v in shards)),
           "skill   = %d files（v20.4 自检通过：含否决表、无 v20.3 表体）"
           % sum(len(fs) for _, _, fs in os.walk(skill_dst)),
           "manifest= %d lines" % len(mani.splitlines())]
    sys.stdout.buffer.write(("\n".join(msg) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
