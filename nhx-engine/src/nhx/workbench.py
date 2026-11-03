"""研究工作台（最小离线版）— 多档对比 + 证据链回溯 + 自包含 HTML 报告。

Stage 7 原则（docs/stage7_plan_and_risks.md）：
- 复用 Stage 6 score_run（canonical_scorer 唯一口径）+ Stage 1 契约 + Stage 5 ReasoningResult；
- 纯离线装配 + 渲染，无前端框架/无外网/不碰 LLM；
- 报告固定含"非临床结论/非医嘱"研究边界标注（约束 5/6）。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from typing import Any

from . import domain, evaluation

# 固定研究边界声明（约束 5/6：不表述为临床准确率/有效性/可执行医嘱）
DISCLAIMER = ("本研究工程产物，仅供方法学研究与审计；非临床诊断、非疗效宣称、"
              "非可执行针刺医嘱。页面数字为研究口径（F1/命中/误差分布）。")


# ---------------------------------------------------------------- 案件过滤/排序（纯函数，CLI + UI 复用）
def filter_by_f1_range(traces: list[dict], per_case_f1: dict[str, float],
                        min_f1: float | None = None, max_f1: float | None = None) -> list[dict]:
    """按 F1 区间过滤 traces（per_case_f1: {case_id: f1}）。None=不界。"""
    def _in(t):
        f = per_case_f1.get(t["case_id"])
        if f is None:
            return True  # 缺该案的记录保留（避免误删）
        if min_f1 is not None and f < min_f1:
            return False
        if max_f1 is not None and f > max_f1:
            return False
        return True
    return [t for t in traces if _in(t)]


def sort_traces(traces: list[dict], per_case_f1: dict[str, float],
                order: str = "asc") -> list[dict]:
    """按 F1 升/降排序（asc=最差在前，便于先看短板；desc=最优在前）。缺 f1 的排末尾。"""
    def _k(t):
        f = per_case_f1.get(t["case_id"])
        if f is None:
            return (1, 0.0)  # 缺 f1 排末尾
        if order == "asc":
            return (0, f)    # 最差（f1 小）在前
        return (0, -f)       # desc：最优（f1 大）在前
    return sorted(traces, key=_k)


def filter_or_subset(traces: list[dict], case_ids: set[str] | None = None) -> list[dict]:
    """按 case_id 子集过滤；None/全量 = 不滤。"""
    if not case_ids:
        return traces
    return [t for t in traces if t["case_id"] in case_ids]


# ---------------------------------------------------------------- 多档对比
def compare_runs(runs_dirs: dict[str, str], gold: dict[str, set],
                 repo_root: str | None = None) -> dict[str, Any]:
    """对同一 gold、多个 runs 目录（执行档/规则版本）并排算分。

    runs_dirs: {label: runs_dir_path}。委托 Stage 6 score_run，不另造口径、不回灌调参。
    """
    table: dict[str, Any] = {}
    seen: set = set()
    for i, (label, path) in enumerate(runs_dirs.items(), start=1):
        # 防 basename 去重（多档可能同名 runs/）：label 带序号保证唯一
        col_key = label if _unique(label, seen) else "%s_%d" % (label, i)
        seen.add(col_key)
        res = evaluation.score_run(path, gold, repo_root=repo_root)
        gh = evaluation.group_hit(path, gold, repo_root=repo_root)
        agg = res["aggregate"]
        table[col_key] = {
            "f1_mean": agg.get("f1_mean"),
            "exact_rate": agg.get("exact_rate"),
            "cases_scored": agg.get("cases_scored"),
            "missing_runs": len(agg.get("missing_runs") or []),
            "error_mix": _error_mix(res),
            "per_case": {c: m["f1"] for c, m in res["per_case"].items()},
            "runs_dir": path,
            # 整组命中（best-subset 上界口径，与 F1 并排；非临床结论）
            "group_hit": {"strict": gh["aggregate"]["strict_hits"],
                          "tau_hits": gh["aggregate"]["tau_hits"],
                          "tau": gh["aggregate"]["tau"],
                          "best_jac_mean": gh["aggregate"]["best_jac_mean"]},
        }
    return {"columns": list(table), "rows": table,
            "scorer": "canonical_scorer (via stage6.score_run)"}


def _unique(label: str, seen: set) -> bool:
    return label not in seen


def _error_mix(res: dict) -> dict[str, int]:
    """误差分布：exact/over/under/mixed 计数。"""
    mix: dict[str, int] = {"exact": 0, "over": 0, "under": 0, "mixed": 0, "na": 0}
    for cid, m in res["per_case"].items():
        mix[evaluation.classify_error(cid, m)] = mix.get(evaluation.classify_error(cid, m), 0) + 1
    return mix


# ---------------------------------------------------------------- 证据链回溯
def _build_point_index(knowledge_items: list[domain.KnowledgeItem]) -> dict[str, list[domain.KnowledgeItem]]:
    """穴位名 → 提及该穴的 KnowledgeItem 列表（供 runs 案 points 回填证据来源定位）。"""
    idx: dict[str, list[domain.KnowledgeItem]] = {}
    for ki in knowledge_items:
        for pn in (ki.point_names or []):
            idx.setdefault(pn, []).append(ki)
    return idx


def case_evidence_trace(case_id: str, runs_dir: str,
                       knowledge_items: list[domain.KnowledgeItem] | None = None,
                       ) -> dict[str, Any]:
    """对一 case 拉"结论 → 证据 → 来源定位"三段证据链。

    - 结论：ReasoningResult（points/layers/audit）——来自 runs_dir 的 run 记录；
    - 证据：引用的 KnowledgeItem（若提供 knowledge_items 池，按 point_names 关联）；
    - 来源：source_path + source_locator（行号锚）；缺段显式标"未提供"。
    """
    pfile = os.path.join(runs_dir, case_id + ".json")
    rec = json.load(io.open(pfile, encoding="utf-8")) if os.path.isfile(pfile) else {}
    points = rec.get("主穴") or rec.get("points") or []
    layers = rec.get("主穴分层") or rec.get("layers") or {}
    audit = (rec.get("推理要点") or rec.get("reasoning_text") or "").split(" | ") if (
        rec.get("推理要点") or rec.get("reasoning_text")) else []
    # 拆并列穴（"a+b" → a, b），构成本案穴位集合
    point_set: set = set()
    for x in points:
        s = str(x or "").strip()
        if not s:
            continue
        point_set.update(t.strip() for t in s.split("+") if t.strip())
    # 证据段：用 point index 关联（pool 非空才建；并列/单穴都覆盖）
    refs: list[dict[str, Any]] = []
    if knowledge_items:
        idx = _build_point_index(knowledge_items)
        seen_ids: set = set()
        for pn in sorted(point_set):
            for ki in idx.get(pn, []):
                if ki.knowledge_id in seen_ids:
                    continue
                seen_ids.add(ki.knowledge_id)
                refs.append({"knowledge_id": ki.knowledge_id, "body": (ki.body or "")[:80],
                             "source_path": ki.source_path, "source_locator": ki.source_locator})
    return {
        "case_id": case_id,
        "conclusion": {"points": points, "layers": layers, "model": rec.get("model"),
                        "audit": audit, "status": str(rec.get("status", "OK")).upper()},
        "evidence": refs,
        "evidence_present": bool(refs),
        "note": ("证据段未提供（knowledge_items 池为空或无 point_names 命中）"
                 if not refs else "证据段已按 point_names 关联"),
    }


# ---------------------------------------------------------------- 离线 HTML
def render_html_report(comparison: dict[str, Any], traces: list[dict[str, Any]],
                       out_path: str) -> str:
    """渲染自包含离线 HTML（内联 CSS + 内联 JSON，可 file:// 打开，确定性输出）。"""
    cmp_rows = "".join(
        ("<tr><td class='lbl'>%s</td><td>%s</td><td>%s</td><td>%s</td>"
         "<td>%s</td><td>%s</td><td>%s</td></tr>") % (
             col,
             _fmt(comparison["rows"][col].get("f1_mean")),
             _fmt(comparison["rows"][col].get("exact_rate")),
             comparison["rows"][col].get("cases_scored"),
             comparison["rows"][col].get("group_hit", {}).get("strict", "—"),
             comparison["rows"][col].get("group_hit", {}).get("tau_hits", "—"),
             _fmt(comparison["rows"][col].get("group_hit", {}).get("best_jac_mean")),
         ) for col in comparison["columns"])
    trace_blocks = []
    for t in traces:
        pts = "、".join(t["conclusion"]["points"]) or "—"
        evid = "".join("<li>%s <code>%s@%s</code></li>" % (
            r.get("body", "")[:40], r.get("source_path", "?"), r.get("source_locator", "?"))
            for r in t["evidence"]) or "<li>（%s）</li>" % t["note"]
        trace_blocks.append(
            "<details><summary>案 %s — %s</summary><pre>%s</pre><ul>%s</ul></details>"
            % (t["case_id"], pts, _json_pretty(t["conclusion"]), evid))
    doc = (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>NHX 研究工作台（离线）</title>\n'
        "<style>\n"
        "body{font-family:system-ui,-apple-system,'Microsoft YaHei',sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#1a1a2e;line-height:1.6}\n"
        ".banner{background:#fff3cd;border:1px solid #f1c40f;border-radius:8px;padding:.75rem 1rem;margin-bottom:1.5rem;font-size:.9rem}\n"
        "h1{font-size:1.4rem}table{border-collapse:collapse;width:100%;margin:1rem 0}\n"
        "th,td{border:1px solid #d0d0d0;padding:.4rem .6rem;text-align:left}th{background:#f5f5f7}\n"
        ".lbl{font-weight:600}details{margin:.4rem 0;border:1px solid #e0e0e0;border-radius:6px;padding:.4rem .6rem}\n"
        "summary{cursor:pointer;font-weight:600}pre{background:#f7f7f9;padding:.6rem;border-radius:4px;font-size:.8rem;white-space:pre-wrap}\n"
        "code{background:#eee;padding:0 .3rem;border-radius:3px}footer{margin-top:2rem;padding-top:1rem;border-top:2px solid #f1c40f;font-size:.8rem;color:#555}\n"
        "</style></head><body>\n"
        '<div class="banner">⚠ ' + DISCLAIMER + "</div>\n"
        "<h1>NHX 针灸研究工作台 — 多档对比与证据回溯（离线）</h1>\n"
        "<p>口径：" + comparison.get("scorer", "") + "</p>\n"
        "<h2>多档对比（研究口径，非临床结论）</h2>\n"
        "<table><thead><tr><th>执行档/版本</th><th>F1 均值</th><th>整组命中率</th><th>评分案数</th>"
        "<th>整组 strict 命中</th><th>整组 Jac≥τ 命中</th><th>best-Jaccard 均值</th></tr></thead>\n"
        "<tbody>" + cmp_rows + "</tbody></table>\n"
        "<p style='font-size:.8rem;color:#555'>整组命中为 best-subset 上界口径（技能输出所有组合方案任一组命中即达标）；"
        "『strict』=某组==gold 全对全齐，『Jac≥τ』=某组 Jaccard≥0.9（允许1穴出入），"
        "best-J=每案取最贴近 gold 那组 Jaccard 再平均。详见 evaluation.group_hit 与 docs 登记。</p>\n"
        "<h2>逐案证据链（结论 → 证据 → 来源定位）</h2>\n"
        + "\n".join(trace_blocks) + "\n"
        + "<footer>" + DISCLAIMER + "</footer>\n"
        + '<script type="application/json" id="payload">' + _json_pretty(
            {"comparison": comparison, "traces": traces}) + "</script>\n"
        "</body></html>"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return out_path


def _fmt(x: Any) -> str:
    if x is None:
        return "—"
    if isinstance(x, float):
        return "%.4f" % x
    return str(x)


def _json_pretty(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)


__all__ = ["compare_runs", "case_evidence_trace", "render_html_report", "DISCLAIMER",
           "filter_by_f1_range", "sort_traces", "filter_or_subset"]
