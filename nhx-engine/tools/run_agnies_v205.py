"""agnes-v20.5 语义重跑 — 真 LLM 执行入口（agnes-3.0-flash 或等价 openai 兼容端点）。

盲法硬规则（沿用 prompt_template_v20_2_baseline.md 口径）：
  1. 单案独立调用；只读本 prompt + 指定 skill 目录（v20.5，已含 M2-11…17 正式条文）；
  2. 禁读仓库历史 / gold / 原案处方 / 判分明细 / 评分脚本 / 历史预测；
  3. 禁联网检索标准答案；references/典型案例示范集.md 禁读；
  4. 上游_上一诊主穴 只可来自本片内前案自产结果。

输入 = 冻结 v20.2 baseline bundle 的 cases/*.md（86 案患者主诉/症状，零新增病例、同批）。
输出 = runs/_agnies_v20_5_semantic/<case>.json（v20.5 语义推理的主穴/分层/参考/推理要点）。

两种用法：
  A) 有 key（默认）：AGNES_API_KEY 设置后直接跑，逐案调用并落 runs。
     AGNES_API_KEY=... AGNES_BASE_URL=... AGNES_MODEL=agnes-3.0-flash \\
         python tools/run_agnies_v205.py
  B) 无 key（离线）：--offline 生成 prompt 包到 runs/_agnies_v20_5_pkg/；
     把 LLM 回复按 <case>.json 放 runs/_agnies_v20_5_pkg/predictions/ 后，
     --ingest 整理成 runs/_agnies_v20_5_semantic/。
"""
import argparse
import io
import json
import os
import re

ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
V202_BUNDLE = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle")
V205_SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis-v20_5", "SKILL.md")
SEM_RUNS = os.path.join(ROOT, "runs", "_agnies_v20_5_semantic")
PKG_DIR = os.path.join(ROOT, "runs", "_agnies_v20_5_pkg")
PRED_DIR = os.path.join(PKG_DIR, "predictions")


def skill_head() -> str:
    """v20.5 SKILL.md 要点（截前 8000 字符，含 M2-11…17 正式条文）。"""
    s = io.open(V205_SKILL, encoding="utf-8").read()
    return s[:8000]


def collect_cases() -> list:
    """86 案盲测输入（v20.2 bundle 的 cases/*.md，零新增病例）。"""
    cases_dir = os.path.join(V202_BUNDLE, "cases")
    out = []
    for f in sorted(os.listdir(cases_dir) if os.path.isdir(cases_dir) else []):
        if f.endswith(".md"):
            out.append((f[:-3], io.open(os.path.join(cases_dir, f), encoding="utf-8").read()))
    return out


def build_prompt(case_md: str, sk: str, case_id: str) -> str:
    return (
        "你是「针灸诊断与实施方案」技能的执行者。这是**盲法回归测试**的单案独立调用。\n"
        "## 硬规则（违反即整批作废）\n"
        "1. 只读：本 prompt + 技能 v20.5（下文 SKILL 要点，含 M2-11…17 正式条文）。\n"
        "2. 禁读：仓库历史目录、gold、原案处方、判分明细、评分脚本、历史预测。\n"
        "3. 禁联网检索标准答案。技能内 references/典型案例示范集.md 禁读。\n"
        "4. 单案独立；唯一例外是上游_上一诊主穴（本片内前案自产结果）。\n"
        "## 输出契约（严格 JSON，原样落盘，勿加 markdown 围栏外的解释）\n"
        '{"case_id": "...", "status": "OK", "model": "agnes-3.0-flash", '
        '"主穴": ["穴名1", ...], "主穴分层": {"对症": "...", "俞募背俞": "...", '
        '"八脉交会": "...", "特效奇穴": "..."}, "临床参考建议": ["..."], '
        '"推理要点": "单操作自检 | 整组纪律 | 逐穴依据"}\n'
        "## 技能 v20.5 要点（含 M2-11…17 盲区词表补强正式条文）\n"
        + sk + "\n"
        "## 本案输入（全部可用输入；未出现字段即原文未记录，不得补猜）\n"
        + case_md + "\n"
    )


def extract_json(text: str) -> dict:
    """从 LLM 回复里抽 JSON（容忍 markdown 围栏 + 前后废话）。"""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("LLM 回复无 JSON 对象：%s" % text[:120])
    return json.loads(m.group(0))


def offline_pkg() -> None:
    """生成 86 份 prompt + predictions 空目录。"""
    os.makedirs(PRED_DIR, exist_ok=True)
    sk = skill_head()
    for cid, md in collect_cases():
        io.open(os.path.join(PKG_DIR, cid + ".prompt.md"), "w",
                encoding="utf-8", newline="\n").write(build_prompt(md, sk, cid))
    print("prompt 包 -> %s（86 份）；LLM 回复放 %s/<case>.json 后跑 --ingest"
          % (PKG_DIR, PRED_DIR))


def ingest() -> None:
    """把 predictions/<case>.json 整理成 runs/_agnies_v20_5_semantic/<case>.json。"""
    os.makedirs(SEM_RUNS, exist_ok=True)
    n = 0
    for f in sorted(os.listdir(PRED_DIR) if os.path.isdir(PRED_DIR) else []):
        if not f.endswith(".json"):
            continue
        cid = f[:-5]
        rec = json.load(io.open(os.path.join(PRED_DIR, f), encoding="utf-8"))
        rec.setdefault("case_id", cid)
        rec.setdefault("status", "OK")
        rec["upstream_skill"] = "v20.5"
        io.open(os.path.join(SEM_RUNS, cid + ".json"), "w", encoding="utf-8",
                newline="\n").write(json.dumps(rec, ensure_ascii=False, indent=2))
        n += 1
    print("ingest %d 份 LLM 预测 -> %s" % (n, SEM_RUNS))
    if n == 0:
        print("（尚无 LLM 回复；先 --offline 拿 prompt 包，回填 predictions 再 --ingest）")


def api() -> None:
    """真 LLM 调用（agnes-3.0-flash，openai 兼容 /chat/completions）。"""
    key = os.environ.get("AGNES_API_KEY")
    if not key:
        raise SystemExit("AGNES_API_KEY 未设置；离线用 --offline / 回填用 --ingest")
    base = os.environ.get("AGNES_BASE_URL", "https://api.agnes.ai/v1").rstrip("/")
    model = os.environ.get("AGNES_MODEL", "agnes-3.0-flash")
    import urllib.request
    os.makedirs(SEM_RUNS, exist_ok=True)
    sk = skill_head()
    for cid, md in collect_cases():
        out_f = os.path.join(SEM_RUNS, cid + ".json")
        if os.path.isfile(out_f):  # 幂等：已有则跳过
            continue
        body = json.dumps({"model": model,
                            "messages": [{"role": "user", "content": build_prompt(md, sk, cid)}],
                            "temperature": 0}).encode()
        req = urllib.request.Request(
            base + "/chat/completions", data=body,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.loads(r.read())
        rec = extract_json(data["choices"][0]["message"]["content"])
        rec.setdefault("case_id", cid)
        rec.setdefault("status", "OK")
        rec["upstream_skill"] = "v20.5"
        io.open(out_f, "w", encoding="utf-8", newline="\n").write(
            json.dumps(rec, ensure_ascii=False, indent=2))
        print("  %s OK" % cid)
    print("semantic runs -> %s" % SEM_RUNS)


def main() -> None:
    ap = argparse.ArgumentParser(description="agnes-v20.5 语义重跑（盲法 86 案）")
    ap.add_argument("--offline", action="store_true", help="生成 prompt 包（不调 LLM）")
    ap.add_argument("--ingest", action="store_true",
                    help="把 predictions/<case>.json 整理成 semantic runs")
    ap.add_argument("--api", action="store_true", help="AGNES_API_KEY 真调 LLM")
    a = ap.parse_args()
    if a.offline:
        offline_pkg()
    elif a.ingest:
        ingest()
    elif a.api:
        api()
    else:
        ap.print_help()
        raise SystemExit("选 --api / --offline / --ingest")


if __name__ == "__main__":
    main()
