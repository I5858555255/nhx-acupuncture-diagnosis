"""盲区案对照表生成器 — 从 v20.2 基线 runs 拉出所有 C0 主穴组 Jaccard=0 的盲区案。

纯离线、零补数据：只读 runs/*.json + SKILL.md 词表（knowledge 池）+
evaluation.group_hit 逐案明细，不新造知识、不调参。

"盲区案"定义（可复核口径）：
  - C0 主穴组（拆并列穴 + 剥括号注解后的纯穴名集合）与 SKILL.md 知识池的
    point_names 交集为空 → 该案取穴在词表里"零命中"。
  - 或 group_hit 逐案 best_jac == 0（所有候选组都不贴近 gold）的盲区案。

输出 Markdown（docs/blind_cases_v202_baseline.md）+ 嵌入 workbench HTML 的审计视图。
"""
from __future__ import annotations

import io
import json
import os
import re
from typing import Any

from . import domain, knowledge, evaluation, workbench

_RULE_HINT = ("主穴", "穴位", "取穴", "治", "配", "M2", "开四关", "整组",
              "八脉交会", "特效", "奇穴", "背俞", "井穴", "原穴")


def _split_points(points: list) -> set[str]:
    """拆并列穴（a+b → a,b）+ 剥离括号注解（头维+率谷(双侧) → 头维,率谷）。"""
    out: set[str] = set()
    for x in points:
        s = str(x or "").strip()
        if not s:
            continue
        s = re.sub(r"[（(][^）)]*[）)]", "", s)
        for t in s.split("+"):
            t = t.strip()
            if t:
                out.add(t)
    return out


def _missing_points(points: list, pool: list[domain.KnowledgeItem],
                    strict: bool = False) -> tuple[set[str], set[str]]:
    """返回 (纯穴名集合, 未在词表命中的穴名集合)。

    strict=False：纯穴名只要在 pool 任一条 point_names 出现即"命中"。
    strict=True：须出现在规则行（body 含强指示词，或行以该穴开头）。
    """
    pure = _split_points(points)
    # 建穴位名 → 是否命中 索引
    hit: set[str] = set()
    for ki in pool:
        for pn in (ki.point_names or []):
            if strict:
                b = ki.body or ""
                if not (any(h in b for h in _RULE_HINT) or b.startswith(pn)):
                    continue
            hit.add(pn)
    missing = {p for p in pure if p not in hit}
    return pure, missing


def blind_case_report(runs_dir: str, pool: list[domain.KnowledgeItem],
                      gold: dict[str, set], repo_root: str | None = None,
                      strict: bool = False) -> dict[str, Any]:
    """逐案拉盲区案明细（C0 Jaccard=0 或词表零命中）。

    返回 {"cases": [ {case_id, points_raw, points_pure, missing, best_group,
                       best_jac, group_hit, status} ... ],
           "total": N, "blind_count": M, "strict_mode": bool}
    """
    gh_per = evaluation.group_hit(runs_dir, gold, repo_root=repo_root,
                                   tau=0.9)["per_case"]
    cases = []
    blind = 0
    for f in sorted(os.listdir(runs_dir) if os.path.isdir(runs_dir) else []):
        if not f.endswith(".json"):
            continue
        cid = f[:-5]
        if cid not in gold:
            continue
        rec = json.load(io.open(os.path.join(runs_dir, f), encoding="utf-8"))
        pts_raw = rec.get("主穴") or rec.get("points") or []
        pure, missing = _missing_points(pts_raw, pool, strict=strict)
        gh = gh_per.get(cid) or {}
        # 盲区判定：C0 组 Jaccard==0（gold 非空）或缺词表命中
        c0_jac = gh.get("group_jacs", {}).get("C0_main")
        is_blind = (gh.get("best_jac", 0.0) == 0.0) or bool(missing)
        if is_blind:
            blind += 1
        cases.append({
            "case_id": cid,
            "status": str(rec.get("status", "OK")).upper(),
            "points_raw": pts_raw,
            "points_pure": sorted(pure),
            "missing": sorted(missing),
            "best_group": gh.get("best_group"),
            "best_jac": gh.get("best_jac"),
            "c0_jac": c0_jac,
            "strict_hit": gh.get("strict"),
            "tau_hit": gh.get("tau_hit"),
            "is_blind": is_blind,
        })
    return {"cases": cases, "total": len(cases), "blind_count": blind,
            "strict_mode": strict}


def render_blind_md(report: dict[str, Any], out_path: str) -> str:
    """渲染 Markdown 审计表（仅盲区案，逐案标注缺失穴名）。"""
    blind = [c for c in report["cases"] if c["is_blind"]]
    lines = ["# 盲区案对照表（v20.2 基线 runs × SKILL.md 词表缺口）",
             "",
             "> 纯离线审计（不补数据、不调参）。『盲区案』= 取穴串拆并列/剥注解后",
             "> 纯穴名集合在 SKILL.md 词表零命中，或 group_hit best-J==0。",
             "> 缺失穴名 = 该案取穴里、SKILL.md 知识池 point_names 未收录的穴。",
             ""]
    if not blind:
        lines.append("（无盲区案）\n")
    else:
        lines.append("| 案号 | 取穴串（原始） | 拆后纯穴名 | 缺失穴名 | best-group | best-J | C0-J |")
        lines.append("|---|---|---|---|---|---|---|")
        for c in blind:
            lines.append(
                "| %s | %s | %s | %s | %s | %.3f | %.3f |" % (
                    c["case_id"],
                    "、".join(str(x) for x in c["points_raw"]) or "—",
                    "、".join(c["points_pure"]) or "—",
                    "、".join(c["missing"]) or "（词表全命中，仅 best-J 低）",
                    c["best_group"] or "—",
                    c["best_jac"] or 0.0,
                    c.get("c0_jac") or 0.0))
        lines.append("")
        lines.append("**盲区案数：%d / %d**（strict 模式：%s）"
                     % (len(blind), report["total"],
                        "是" if report["strict_mode"] else "否（上界口径）"))
    io.open(out_path, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    return out_path


__all__ = ["blind_case_report", "render_blind_md", "split_points", "missing_points"]
