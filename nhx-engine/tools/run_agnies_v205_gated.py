import io, os, json, re, sys, time
sys.path.insert(0, "src")
ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
V205_SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis-v20_5", "SKILL.md")
CASES = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "cases")
OUT_DIR = os.path.join(ROOT, "runs", "_agnies_v20_5_gated")
BASE = "https://apihub.agnes-ai.com/v1"
MODEL = "agnes-3.0-flash"
KEY = os.environ.get("AGNES_API_KEY", "")

# 触发词门控：M2-11…17 的触发词 + 决策树补强锚的触发词
M2_TRIGGERS = {
    "M2-11": ["头痛", "偏头痛", "巅顶痛", "颈后痛"],
    "M2-12": ["项强", "眩晕", "头痛连项"],
    "M2-13": ["虚劳", "久病", "乏力", "纳差", "慢性虚损"],
    "M2-14": ["腰痛", "腘痛", "筋急", "腘后"],
    "M2-15": ["足跟痛", "肾经急症"],
    "M2-16": ["肾虚", "耳鸣", "腰膝酸软"],
    "M2-17": ["筋痛", "胁痛", "挛急"],
}
ALL_TRIGGERS = {m: t for m, t in M2_TRIGGERS.items()}

def has_trigger(case_md):
    """判断 case_md 里是否含任何 M2 触发词。"""
    hits = []
    for m, trigs in ALL_TRIGGERS.items():
        for t in trigs:
            if t in case_md:
                hits.append("%s(%s)" % (m, t))
                break
    return hits

def skill_gated() -> str:
    """v20.5 门控版 SKILL 要点：M2-11…17 条文 + 门控纪律。"""
    s = io.open(V205_SKILL, encoding="utf-8").read()
    i = s.find("## 附录·v20.5 正式条文")
    j = s.find("## 附录·v13") if s.find("## 附录·v13") > i else -1
    block = s[i:j] if j > 0 else s[i:i+8000]
    gate_note = (
        "\n## 触发词门控纪律（v20.5-gated，新增，取代整组/裁量两版纪律）\n"
        "- M2-11…17 条文**只在本案输入含对应触发词时启用**：\n"
        "  M2-11 头面部远道对症组 → 触发词：头痛/偏头痛/巅顶痛/颈后痛\n"
        "  M2-12 项强风府通督组 → 触发词：项强/眩晕/头痛连项\n"
        "  M2-13 膏肓虚劳强壮组 → 触发词：虚劳/久病/乏力/纳差/慢性虚损\n"
        "  M2-14 委中放血组 → 触发词：腰痛/腘痛/筋急/腘后\n"
        "  M2-15 水泉肾经郄穴组 → 触发词：足跟痛/肾经急症\n"
        "  M2-16 太溪肾原强壮组 → 触发词：肾虚/耳鸣/腰膝酸软\n"
        "  M2-17 阳陵泉筋会组 → 触发词：筋痛/胁痛/挛急\n"
        "- **无对应触发词时，M2-11…17 条文完全不启用**，按 v20.2 基线取穴（不改动）。\n"
        "- 命中触发词后，按单操作自检 + 1–3 穴裁量**裁组**（不整组并穴）。\n"
        "- 门控纪律目的：避免 M2 词表扰动无触发词案的取穴分布（整组/裁量版 80+ 案被扰动的 FP 净增问题）。\n"
    )
    return block + gate_note

def build_prompt(case_md, sk, cid, has_trig, retry_hint=""):
    """门控版 prompt：无触发词 → v20.2 基线；有触发词 → v20.5 裁量。"""
    gate_block = ""
    if has_trig:
        gate_block = (
            "\n## 本案 M2 触发词命中\n"
            "本案输入含以下 M2 触发词（启用对应 M2 条文，按 1–3 穴裁量裁组，不整组并穴）：\n"
            + "；".join(has_trig) + "\n"
        )
    else:
        gate_block = (
            "\n## 本案 M2 触发词未命中\n"
            "本案输入**不含** M2-11…17 任何触发词，**M2-11…17 条文完全不启用**，"
            "按 v20.2 基线取穴（不改动 v20.2 答案）。\n"
        )
    base = (
        "你是「针灸诊断与实施方案」技能的执行者。这是**盲法回归测试**的单案独立调用。\n"
        "## 硬规则\n"
        "1. 只读：本 prompt + 技能 v20.5-gated（下文 SKILL 要点，含 M2-11…17 + 触发词门控纪律）。\n"
        "2. 禁读：仓库历史目录、gold、原案处方、判分明细、评分脚本、历史预测。\n"
        "3. 禁联网检索标准答案。技能内 references/典型案例示范集.md 禁读。\n"
        "4. 单案独立；唯一例外是上游_上一诊主穴（本片内前案自产结果）。\n"
        "## 触发词门控纪律（v20.5-gated 核心）\n"
        "M2-11…17 条文**只在本案输入含对应触发词时启用**；无触发词时完全不启用、按 v20.2 基线取穴。"
        "命中触发词后按单操作自检 + 1–3 穴裁量裁组（不整组并穴），余穴与主证重复/冲突时以主证为准、"
        "余穴并入临床参考建议。\n"
        + gate_block +
        "## 输出契约（严格合法 JSON 对象，原样落盘）\n"
        '{"case_id":"...","status":"OK","model":"agnes-3.0-flash",'
        '"主穴":["穴名1"],"主穴分层":{"对症":"...","俞募背俞":"...","八脉交会":"...","特效奇穴":"..."},'
        '"临床参考建议":["..."],"推理要点":"触发词门控 | 单操作自检 | 裁量纪律 | 逐穴依据"}\n'
        "## 技能 v20.5-gated 要点（M2-11…17 + 触发词门控纪律）\n" + sk + "\n"
        "## 本案输入（全部可用输入；未出现字段即原文未记录，不得补猜）\n" + case_md + "\n"
    )
    if retry_hint:
        base += "\n## 上次输出 JSON 语法错误，重发（务必合法 JSON）\n" + retry_hint
    return base

def call(prompt, timeout=300):
    body = json.dumps({"model": MODEL,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0}).encode()
    req = urllib.request.Request(BASE + "/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + KEY,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

def extract_json(text):
    try:
        return json.loads(text.strip())
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object: " + text[:120])
    s = m.group(0)
    try:
        return json.loads(s)
    except Exception:
        pass
    s2 = s[:s.rfind("}") + 1] if "}" in s else s
    try:
        return json.loads(s2)
    except Exception:
        pass
    fixed = re.sub(r'([^\s,{}:\[)\]])\s*([{}[\]])', r'\1, \2', s2)
    fixed = re.sub(r',\s*([}\]])', r'\1', fixed)
    return json.loads(fixed)

import urllib.request
sk = skill_gated()
os.makedirs(OUT_DIR, exist_ok=True)
cases = sorted([f[:-3] for f in os.listdir(CASES) if f.endswith(".md")])
print("盲测案数: %d（v20.5-gated 触发词门控 -> %s）" % (len(cases), OUT_DIR))

# 预统计：多少案有触发词
gated = []
no_gate = []
for cid in cases:
    md = io.open(os.path.join(CASES, cid + ".md"), encoding="utf-8").read()
    hits = has_trigger(md)
    if hits:
        gated.append(cid)
    else:
        no_gate.append(cid)
print("  触发词命中案数: %d | 无触发词案数: %d" % (len(gated), len(no_gate)))

done = 0
errors = []
for cid in cases:
    out_f = os.path.join(OUT_DIR, cid + ".json")
    if os.path.isfile(out_f):
        done += 1
        continue
    md = io.open(os.path.join(CASES, cid + ".md"), encoding="utf-8").read()
    hits = has_trigger(md)
    ok = False
    for attempt in range(4):
        try:
            data = call(build_prompt(md, sk, cid, bool(hits)))
            rec = extract_json(data["choices"][0]["message"]["content"])
            rec.setdefault("case_id", cid)
            rec.setdefault("status", "OK")
            rec["upstream_skill"] = "v20.5-gated"
            rec["m2_trigger_hits"] = hits  # 门控记录
            io.open(out_f, "w", encoding="utf-8", newline="\n").write(
                json.dumps(rec, ensure_ascii=False, indent=2))
            done += 1
            ok = True
            if done % 10 == 0:
                print("  完成 %d/86" % done)
            break
        except Exception as e:
            if attempt < 3:
                time.sleep(2)
            else:
                errors.append((cid, str(e)[:120]))
                print("  ! 失败 %s: %s" % (cid, str(e)[:100]))
    if not ok:
        continue
print("\n=== 汇总 ===")
print("成功: %d/86，失败: %d" % (done - len(errors), len(errors)))
for cid, e in errors:
    print("  失败案:", cid, "->", e)
n_ok = n_bad = 0
for f in sorted(os.listdir(OUT_DIR)):
    if not f.endswith(".json"):
        continue
    try:
        json.load(io.open(os.path.join(OUT_DIR, f), encoding="utf-8"))
        n_ok += 1
    except Exception:
        n_bad += 1
print("落盘校验: 合法 %d，非法 %d" % (n_ok, n_bad))
