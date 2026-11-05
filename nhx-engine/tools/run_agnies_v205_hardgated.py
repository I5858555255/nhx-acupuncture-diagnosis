"""v20.5-gated 代码层硬门控重跑：82 无触发词案零扰动（直接拷 v20.2 runs）
+ 4 触发词案 agnes-3.0-flash 按 v20.5 裁量重跑，合成 86 案全新 runs。

方法学核心（区别于 §9 的 prompt 层软门控）：
- 无触发词案（82/86）：不经 LLM，直接以 v20.2 冻结 runs 为主穴/分层（零扰动、零风险）；
- 触发词案（4/86）：调 agnes-3.0-flash + v20.5 裁量版 SKILL，按 1–3 穴裁量重推理；
- 合成 runs/_agnies_v20_5_hardgated/：86 案齐全，标记 upstream_skill 来源。

输出 = 全新 runs 目录（零新增病例，同批 86 案）。纯离线 + 4 案 LLM 调用。
"""
import io, os, json, re, time, urllib.request

ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
V202_RUNS = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "runs")
V205_SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis-v20_5", "SKILL.md")
OUT_DIR = os.path.join(ROOT, "runs", "_agnies_v20_5_hardgated")
BASE = "https://apihub.agnes-ai.com/v1"
MODEL = "agnes-3.0-flash"
KEY = os.environ.get("AGNES_API_KEY", "")

M2_TRIGGERS = {
    "M2-11": ["头痛", "偏头痛", "巅顶痛", "颈后痛"],
    "M2-12": ["项强", "眩晕", "头痛连项"],
    "M2-13": ["虚劳", "久病", "乏力", "纳差", "慢性虚损"],
    "M2-14": ["腰痛", "腘痛", "筋急", "腘后"],
    "M2-15": ["足跟痛", "肾经急症"],
    "M2-16": ["肾虚", "耳鸣", "腰膝酸软"],
    "M2-17": ["筋痛", "胁痛", "挛急"],
}


def has_trigger(text):
    hits = []
    for m, trigs in M2_TRIGGERS.items():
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
    sk = io.open(V205_SKILL, encoding="utf-8").read()
    sk_block = sk[:8000]
    cases_dir = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "cases")
    cases = sorted([f[:-3] for f in os.listdir(cases_dir) if f.endswith(".md")])
    print("盲测案数: %d（v20.5 代码层硬门控 -> %s）" % (len(cases), OUT_DIR))

    n_copied = 0
    n_llm = 0
    errors = []
    for cid in cases:
        out_f = os.path.join(OUT_DIR, cid + ".json")
        # 读 v20.2 runs 记录（主穴 + 分层 + 案 md 用于触发词判定）
        v202_rec = json.load(io.open(os.path.join(V202_RUNS, cid + ".json"), encoding="utf-8"))
        case_md = io.open(os.path.join(cases_dir, cid + ".md"), encoding="utf-8").read()
        hits = has_trigger(case_md + " " + json.dumps(v202_rec, ensure_ascii=False))

        if not hits:
            # 无触发词 → 零扰动：直接拷 v20.2 runs（主穴/分层保持 v20.2 基线）
            rec = dict(v202_rec)
            rec["case_id"] = cid
            rec["status"] = "OK"
            rec["upstream_skill"] = "v20.2-copied"
            rec["hardgate"] = "no-trigger: copied v20.2 runs verbatim (zero perturbation)"
            rec["m2_trigger_hits"] = []
            io.open(out_f, "w", encoding="utf-8", newline="\n").write(
                json.dumps(rec, ensure_ascii=False, indent=2))
            n_copied += 1
            continue

        # 触发词 → agnes 裁量重跑
        ok = False
        for attempt in range(5):
            try:
                data = call(build_prompt(case_md, sk_block, cid, hits))
                rec = extract_json(data["choices"][0]["message"]["content"])
                rec.setdefault("case_id", cid)
                rec.setdefault("status", "OK")
                rec["upstream_skill"] = "v20.5-caliber-llm"
                rec["hardgate"] = "trigger-hit: agnes-3.0-flash v20.5 caliber re-run"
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
                else:
                    time.sleep(2)
        if not ok:
            # 全部失败 → 兜底用 v20.2 runs（保证 86 案齐全）
            rec = dict(v202_rec)
            rec["case_id"] = cid
            rec["status"] = "OK"
            rec["upstream_skill"] = "v20.2-fallback"
            rec["hardgate"] = "trigger-hit but LLM failed 5x, fell back to v20.2 runs"
            rec["m2_trigger_hits"] = hits
            io.open(out_f, "w", encoding="utf-8", newline="\n").write(
                json.dumps(rec, ensure_ascii=False, indent=2))
            errors.append((cid, "fallback to v20.2"))

    print("\n=== 汇总 ===")
    print("无触发词案（拷 v20.2 runs，零扰动）: %d" % n_copied)
    print("触发词案（agnes 裁量重跑）: %d（失败兜底 %d）" % (n_llm, len(errors)))
    for cid, e in errors:
        print("  案:", cid, "->", e)
    # 校验 86 案齐全 + 全合法 JSON
    n_ok = 0
    for f in sorted(os.listdir(OUT_DIR)):
        if not f.endswith(".json"):
            continue
        try:
            json.load(io.open(os.path.join(OUT_DIR, f), encoding="utf-8"))
            n_ok += 1
        except Exception:
            pass
    print("落盘: %d 案齐全（86/86 应全合法 JSON）" % n_ok)


if __name__ == "__main__":
    main()
