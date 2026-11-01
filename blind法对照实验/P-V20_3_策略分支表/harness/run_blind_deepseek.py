#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""v20.2 基线盲法批量执行器（DeepSeek 官方 API 直连版）。

- 直连 https://api.deepseek.com（OpenAI 兼容 chat/completions），模型 deepseek-flash，
  非思考模式（temperature=0；不启用 thinking 参数——本模型按 docs 默认即思考，
  显式传 "thinking": {"type": "disabled"} 若端点不支持则忽略该键）；
- 逐案：读 bundle/prompts/<shard>_<n>_<case>.txt → API → 剥围栏解析 JSON → runs/<case>.json；
- 分片/链内保序、断点续跑、重试 1 次，与 run_blind_omp.py 同构；
- API key 不写入仓库：运行时经环境变量 DSH_DEEPSEEK_API_KEY 传入。

用法：
  $env:DEEPSEEK_API_KEY = "sk-..."   # 会话内注入，不落盘
  python run_blind_deepseek.py [--bundle <dir>] [--limit N]
"""
import argparse
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-flash"
MAX_TOKENS = 32768
TIMEOUT = 600


def parse_model_output(raw, case_id):
    """剥围栏，取 JSON 对象；返回 dict 或 None。与 run_blind_omp.py 同口径。"""
    if not raw:
        return None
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
    if not isinstance(d, dict):
        return None
    d.setdefault("case_id", case_id)
    return d


def call_api(prompt_text, key):
    """单次 chat/completions；返回 (content, usage) 或 (None, None)。

    默认思考档（deepseek-flash 默认 thinking=high，与 v19 盲法批同档可比；
    实测 reasoning_effort=low 会致 JSON 崩坏，不采用）。
    temperature=0；prompt 末尾追加 JSON 严格指令（不改动 7 条硬规则，
    仅防执行者把 JSON 写进 markdown 围栏/附加文字导致解析失败）。
    """
    prompt = prompt_text + (
        "\n\n== 输出格式硬约束（本批追加）==\n"
        "只输出一个 JSON 对象：第一字符必须是 {，最后一字符必须是 }；"
        "不要 markdown 代码围栏，不要 JSON 之外的任何文字（解释/前言/结尾一律不要）。"
        "你是单轮文本模型，没有工具可用，不得输出工具调用标记（Bash/XML 工具块），"
        "不得以 <DSML> 或类似标记开头；直接写 JSON。"
    )
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": MAX_TOKENS,
        "temperature": 0,
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            j = json.loads(r.read().decode("utf-8"))
        choice = j["choices"][0]
        content = choice.get("message", {}).get("content") or ""
        usage = j.get("usage") or {}
        return content, usage
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8", errors="replace")
        sys.stdout.buffer.write(
            ("[api] HTTP %s: %s\n" % (e.code, err[:300])).encode("utf-8"))
        return None, None
    except Exception as e:
        sys.stdout.buffer.write(("[api] %s\n" % e).encode("utf-8"))
        return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=None)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("DSH_DEEPSEEK_API_KEY")
    if not key:
        sys.exit("缺 API key：请设 DSH_DEEPSEEK_API_KEY（不要写进文件）")

    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    bundle = a.bundle or os.path.join(
        root, "_blind_bundle_out", "blind_v20_2_baseline_bundle")
    prompts = os.path.join(bundle, "prompts")
    runs = os.path.join(bundle, "runs_deepseek")
    os.makedirs(runs, exist_ok=True)
    print("bundle = %s" % bundle, flush=True)
    print("runs   = %s（与 agnes runs/ 分目录，互不污染）" % runs, flush=True)

    plan = json.load(io.open(os.path.join(bundle, "run_plan.json"), encoding="utf-8"))
    idx = json.load(io.open(os.path.join(bundle, "cases", "_index.json"), encoding="utf-8"))
    order = []
    for shard, ids in plan["shards"].items():
        for c in ids:
            order.append((shard, idx["cases"][c]["order_in_shard"], c))
    print("shards = %s" % {k: len(v) for k, v in plan["shards"].items()}, flush=True)
    if a.limit:
        order = order[:a.limit]
    print("本轮执行 %d 案" % len(order), flush=True)

    tot_in = tot_out = 0
    done = ok = skip_new = fail = 0
    for shard, n, c in order:
        rpath = os.path.join(runs, "%s.json" % c)
        if os.path.exists(rpath):
            try:
                d = json.load(io.open(rpath, encoding="utf-8"))
                if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                    done += 1
                    print("  [skip-已有] %s" % c, flush=True)
                    continue
            except Exception:
                pass
        pf = os.path.join(prompts, "%s_%02d_%s.txt" % (shard, n, c))
        prompt = io.open(pf, encoding="utf-8").read()

        content, usage = call_api(prompt, key)
        d = parse_model_output(content, c)
        if d is None:
            print("  [retry] %s 首次解析失败" % c, flush=True)
            time.sleep(3)
            content, usage = call_api(prompt, key)
            d = parse_model_output(content, c)
        if usage:
            tot_in += usage.get("prompt_tokens", 0)
            tot_out += usage.get("completion_tokens", 0)
        if d is None:
            d = {"case_id": c, "shard": shard, "status": "SKIPPED",
                 "reason": "deepseek-flash 输出无法解析为 JSON（已重试 1 次）",
                 "model": MODEL,
                 "timestamp": datetime.now(timezone.utc).isoformat()}
            skip_new += 1
        else:
            d["model"] = MODEL
            d["timestamp"] = datetime.now(timezone.utc).isoformat()
            if usage:
                d["usage"] = usage
            if str(d.get("status", "OK")).upper() == "OK" and d.get("主穴"):
                ok += 1
            else:
                skip_new += 1
        io.open(rpath, "w", encoding="utf-8", newline="\n").write(
            json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        line = "  [%d/%d] %s -> %s" % (done + ok + skip_new + fail + 1, len(order),
                                        c, d.get("status", "?"))
        if usage:
            line += "  (in=%d out=%d)" % (usage.get("prompt_tokens", 0),
                                          usage.get("completion_tokens", 0))
        print(line, flush=True)
    print("== 完成：已存在 %d / 本轮 OK %d / SKIPPED %d ==" % (done, ok, skip_new), flush=True)
    print("== token 用量（本轮新跑）：prompt=%d completion=%d ==" % (tot_in, tot_out), flush=True)


if __name__ == "__main__":
    main()
