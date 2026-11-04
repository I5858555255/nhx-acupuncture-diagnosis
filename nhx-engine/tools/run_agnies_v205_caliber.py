"""agnes-v20.5 裁量版语义重跑 — 86 案盲测到 runs/_agnies_v20_5_caliber/。

与整组版 runs/_agnies_v20_5_semantic/ 的差别：
- 喂给 LLM 的 SKILL 要点 = doubao-acupuncture-diagnosis-v20_5/SKILL.md 的"裁量版"条文
  （M2-11…17 命中触发词后按单操作自检 + 1–3 穴裁量裁组，不整组并穴）；
- 输出 JSON 契约同整组版；
- 盲法 86 案输入 = 冻结 v20.2 bundle 的 cases/*.md（零新增病例）。
"""
import io, json, os, re, time, urllib.request, urllib.error

ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
V205_SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis-v20_5", "SKILL.md")
CASES = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "cases")
OUT_DIR = os.path.join(ROOT, "runs", "_agnies_v20_5_caliber")
BASE = "https://apihub.agnes-ai.com/v1"
MODEL = "agnes-3.0-flash"
KEY = os.environ.get("AGNES_API_KEY", "")

def skill_caliber() -> str:
    """v20.5 裁量版 SKILL 要点：正式条文段（含裁量纪律）+ 一页决策树补强锚（截 8000 字）。"""
    s = io.open(V205_SKILL, encoding="utf-8").read()
    i = s.find("## 附录·v20.5 正式条文")
    return (s[i:i+8000] if i > 0 else s[:8000])

def build_prompt(case_md, sk, cid, retry_hint=""):
    base = (
        "你是「针灸诊断与实施方案」技能的执行者。这是**盲法回归测试**的单案独立调用。\n"
        "## 硬规则\n"
        "1. 只读：本 prompt + 技能 v20.5 裁量版（下文 SKILL 要点，含 M2-11…17 + 裁量纪律）。\n"
        "2. 禁读：仓库历史目录、gold、原案处方、判分明细、评分脚本、历史预测。\n"
        "3. 禁联网检索标准答案。技能内 references/典型案例示范集.md 禁读。\n"
        "4. 单案独立；唯一例外是上游_上一诊主穴（本片内前案自产结果）。\n"
        "## 裁量纪律（v20.5 裁量版核心）\n"
        "M2-11…17 命中触发词后，按单操作自检 + 1–3 穴裁量**裁组**——只取本案辨证信号最相关的 1–3 穴，"
        "不整组并穴；该组余穴与主证重复/冲突时以主证为准、余穴并入临床参考建议。\n"
        "## 输出契约（严格合法 JSON 对象，原样落盘）\n"
        '{"case_id":"...","status":"OK","model":"agnes-3.0-flash",'
        '"主穴":["穴名1"],"主穴分层":{"对症":"...","俞募背俞":"...","八脉交会":"...","特效奇穴":"..."},'
        '"临床参考建议":["..."],"推理要点":"单操作自检 | 裁量纪律 | 逐穴依据"}\n'
        "## 技能 v20.5 裁量版要点（M2-11…17 + 裁量纪律 + 决策树补强锚）\n" + sk + "\n"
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

sk = skill_caliber()
os.makedirs(OUT_DIR, exist_ok=True)
cases = sorted([f[:-3] for f in os.listdir(CASES) if f.endswith(".md")])
print("盲测案数: %d（v20.5 裁量版 -> %s）" % (len(cases), OUT_DIR))

done = 0
errors = []
for cid in cases:
    out_f = os.path.join(OUT_DIR, cid + ".json")
    if os.path.isfile(out_f):
        done += 1
        continue
    md = io.open(os.path.join(CASES, cid + ".md"), encoding="utf-8").read()
    ok = False
    for attempt in range(4):
        try:
            data = call(build_prompt(md, sk, cid))
            rec = extract_json(data["choices"][0]["message"]["content"])
            rec.setdefault("case_id", cid)
            rec.setdefault("status", "OK")
            rec["upstream_skill"] = "v20.5-caliber"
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
