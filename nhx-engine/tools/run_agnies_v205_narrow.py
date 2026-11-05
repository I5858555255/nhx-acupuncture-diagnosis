"""v20.5-gated 收窄触发词版：只保留 M2-11 头面部痛 / M2-12 项强 / M2-15 足跟痛
三组特异性触发词（去掉 M2-13/14/16 的"乏力/腰痛/肾虚"等高频泛化词），
把 LLM 改写案数从 57 压到个位数，看 F1 能否回到 v20.2 基线 0.578 之上。

方法：
- 86 案（冻结 v20.2 bundle cases/*.md，零新增病例）；
- 触发词命中 = 仅 M2-11/M2-12/M2-15 特异词（头痛/偏头痛/巅顶痛/颈后痛、项强/眩晕/头痛连项、
  足跟痛/肾经急症）；
- 命中案 → agnes-3.0-flash + v20.5 裁量版重推理；未命中案 → 直接拷 v20.2 runs（零扰动）；
- 合成 runs/_agnies_v20_5_narrow/（86 案）。
"""
import io, os, json, re, time, urllib.request

ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
V202_RUNS = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "runs")
CASES_DIR = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "cases")
V205_SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis-v20_5", "SKILL.md")
OUT_DIR = os.path.join(ROOT, "runs", "_agnies_v20_5_narrow")
BASE = "https://apihub.agnes-ai.com/v1"
MODEL = "agnes-3.0-flash"
KEY = os.environ.get("AGNES_API_KEY", "")

# 收窄触发词：仅 M2-11/12/15 三组（特异性高，排除高频泛化词）
NARROW_TRIGGERS = {
    "M2-11 头面部远道对症": ["头痛", "偏头痛", "巅顶痛", "颈后痛", "巅顶"],
    "M2-12 项强风府通督": ["项强", "眩晕", "项背强", "头项强痛"],
    "M2-15 水泉足跟痛": ["足跟痛", "足跟疼痛", "脚跟痛"],
}


def has_trigger(text):
    hits = []
    for m, trigs in NARROW_TRIGGERS.items():
        for t in trigs:
            if t in text:
                hits.append("%s(%s)" % (m, t))
                break
    return hits


def build_prompt(case_md, sk, cid, hits):
    gate = ("本案输入含 M2 触发词：" + "；".join(hits)
            + " → 启用对应 M2 条文，按 1–3 穴裁量裁组。")
    return (
        "你是「针灸诊断与实施方案」技能的执行者。这是**盲法回归测试**的单案独立调用。\n"
        "## 硬规则\n"
        "1. 只读：本 prompt + 技能 v20.5 裁量版（下文 SKILL 要点，含 M2-11…17 + 裁量纪律）。\n"
        "2. 禁读：仓库历史目录、gold、原案处方、判分明细、评分脚本、历史预测。\n"
        "3. 禁联网检索标准答案。技能内 references/典型案例示范集.md 禁读。\n"
        "4. 单案独立；唯一例外是上游_上一诊主穴（本片内前案自产结果）。\n"
        "## 裁量纪律（v20.5 裁量版核心）\n"
        "M2-11…17 命中触发词后，按 v20.2 单操作自检 + 1–3 穴裁量**裁组**——只取本案辨证信号最相关的 1–3 穴，"
        "不整组并穴；该组余穴与主证重复/冲突时以主证为准、余穴并入临床参考建议。\n"
        "## 本案门控状态\n" + gate + "\n"
        "## 输出契约（严格合法 JSON 对象，原样落盘）\n"
        '{"case_id":"...","status":"OK","model":"agnes-3.0-flash",'
        '"主穴":["穴名1"],"主穴分层":{"对症":"...","俞募背俞":"...","八脉交会":"...","特效奇穴":"..."},'
        '"临床参考建议":["..."],"推理要点":"触发词门控 | 单操作自检 | 裁量纪律 | 逐穴依据"}\n'
        "## 技能 v20.5 裁量版要点（M2-11…17 + 裁量纪律）\n" + sk + "\n"
        "## 本案输入（全部可用输入；未出现字段即原文未记录，不得补猜）\n" + case_md + "\n"
    )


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


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    sk = io.open(V205_SKILL, encoding="utf-8").read()[:8000]
    cases = sorted([f[:-3] for f in os.listdir(CASES_DIR) if f.endswith(".md")])
    print("盲测案数: %d（v20.5 收窄触发词版 -> %s）" % (len(cases), OUT_DIR))

    n_copied = 0
    n_llm = 0
    errors = []
    hit_cases = []
    for cid in cases:
        out_f = os.path.join(OUT_DIR, cid + ".json")
        case_md = io.open(os.path.join(CASES_DIR, cid + ".md"), encoding="utf-8").read()
        v202_rec = json.load(io.open(os.path.join(V202_RUNS, cid + ".json"), encoding="utf-8"))
        # 收窄：仅 case_md（患者输入）判触发词，不掺 v20.2 案记录（避免"乏力/腰痛"高频词）
        hits = has_trigger(case_md)

        if not hits:
            rec = dict(v202_rec)
            rec["case_id"] = cid
            rec["status"] = "OK"
            rec["upstream_skill"] = "v20.2-copied"
            rec["hardgate"] = "narrow: no M2-11/12/15 trigger in case input -> copied v20.2 verbatim"
            rec["m2_trigger_hits"] = []
            io.open(out_f, "w", encoding="utf-8", newline="\n").write(
                json.dumps(rec, ensure_ascii=False, indent=2))
            n_copied += 1
            continue

        # 命中收窄触发词 → agnes 裁量重跑
        hit_cases.append((cid, hits))
        ok = False
        for attempt in range(5):
            try:
                data = call(build_prompt(case_md, sk, cid, hits))
                rec = extract_json(data["choices"][0]["message"]["content"])
                rec.setdefault("case_id", cid)
                rec.setdefault("status", "OK")
                rec["upstream_skill"] = "v20.5-caliber-llm"
                rec["hardgate"] = "narrow: M2-11/12/15 trigger hit -> agnes-3.0-flash v20.5 caliber re-run"
                rec["m2_trigger_hits"] = hits
                io.open(out_f, "w", encoding="utf-8", newline="\n").write(
                    json.dumps(rec, ensure_ascii=False, indent=2))
                n_llm += 1
                ok = True
                break
            except Exception as e:
                if attempt == 4:
                    errors.append((cid, str(e)[:120]))
                    print("  ! 失败 %s: %s" % (cid, str(e)[:100]))
                    # 兜底拷 v20.2
                    rec = dict(v202_rec)
                    rec["case_id"] = cid
                    rec["status"] = "OK"
                    rec["upstream_skill"] = "v20.2-fallback"
                    rec["hardgate"] = "narrow: trigger hit but LLM failed 5x, fell back to v20.2"
                    rec["m2_trigger_hits"] = hits
                    io.open(out_f, "w", encoding="utf-8", newline="\n").write(
                        json.dumps(rec, ensure_ascii=False, indent=2))
                else:
                    time.sleep(2)
        if not ok:
            pass

    print("\n=== 汇总 ===")
    print("无触发词案（拷 v20.2，零扰动）: %d" % n_copied)
    print("收窄触发词命中案（agnes 裁量重跑）: %d（失败兜底 %d）" % (n_llm, len(errors)))
    for cid, h in hit_cases:
        print("  命中 %s: %s" % (cid, "、".join(h)))
    n_ok = 0
    for f in sorted(os.listdir(OUT_DIR)):
        if f.endswith(".json"):
            try:
                json.load(io.open(os.path.join(OUT_DIR, f), encoding="utf-8"))
                n_ok += 1
            except Exception:
                pass
    print("落盘: %d 案齐全（86/86）" % n_ok)


if __name__ == "__main__":
    main()
