"""v20.2 基线能力画像单页生成器 — 纯离线汇总"数字底稿"。

合成：F1 均值 / exact rate / 整组 strict·tau 命中 / best-Jaccard 均值 / 盲区案数 /
缺口穴名 top / group-hit 逐案明细。全读 v20.2 基线 runs + gold + SKILL.md，
零补数据、零调参，输出自包含 HTML（无外网）。

给"达到原医案水准"这条结论提供一份可复看的数字底稿（研究口径，非临床结论）。
"""
from __future__ import annotations

import io
import json
import os
import re
from collections import Counter
from typing import Any

from . import domain, knowledge, evaluation, blind_cases

DISCLAIMER = ("本研究工程产物，仅供方法学研究与审计；非临床诊断、非疗效宣称、"
               "非可执行针刺医嘱。页面数字为研究口径（F1/命中/误差分布）。")


def _gap_top(runs_dir: str, pool: list[domain.KnowledgeItem],
              gold: dict[str, set], strict: bool = False, top_n: int = 10) -> list[tuple[str, int]]:
    """盲区案取穴里、词表未收录的缺失穴名频次 top。"""
    rep = blind_cases.blind_case_report(runs_dir, pool, gold, strict=strict)
    c: Counter = Counter()
    for case in rep["cases"]:
        for x in case["missing"]:
            c[x] += 1
    return c.most_common(top_n)


def capability_profile(runs_dir: str, gold: dict[str, set],
                       repo_root: str, pool: list[domain.KnowledgeItem] | None = None,
                       tau: float = 0.9, top_n: int = 10) -> dict[str, Any]:
    """聚合 v20.2 基线能力画像（单列数字底稿）。"""
    pool = pool or []
    sc = evaluation.score_run(runs_dir, gold, repo_root=repo_root)
    agg = sc.get("aggregate", {})
    gh = evaluation.group_hit(runs_dir, gold, repo_root=repo_root, tau=tau)
    gaps = _gap_top(runs_dir, pool, gold, strict=False, top_n=top_n)
    blind = blind_cases.blind_case_report(runs_dir, pool, gold, strict=False)
    return {
        "f1_mean": agg.get("f1_mean"),
        "exact_rate": agg.get("exact_rate"),
        "cases": agg.get("cases_scored"),
        "per_case": sc.get("per_case", {}),
        "group_hit": gh["aggregate"],
        "per_case_gh": gh["per_case"],
        "blind_total": blind["total"],
        "blind_count": blind["blind_count"],
        "gap_top": gaps,
        "scorer": sc.get("scorer", ""),
        "tau": tau,
    }


def render_profile_html(profile: dict[str, Any], out_path: str) -> str:
    """渲染自包含离线能力画像单页（无外网、确定性）。"""
    gh = profile["group_hit"]
    f1 = profile["f1_mean"]
    gap_lines = "".join("<tr><td class='lbl'>%s</td><td>%d</td></tr>" % (n, k)
                        for n, k in profile["gap_top"]) or "<tr><td>（无）</td></tr>"
    # group-hit 逐案明细（只列 strict 命中 + best-J top/bottom，避免 86 行刷屏）
    per = profile.get("per_case_gh", {})
    strict_hits = sorted([c for c, v in per.items() if v.get("strict")],
                         key=lambda c: per[c].get("best_jac", 0), reverse=True)
    rank = sorted(per.items(), key=lambda kv: kv[1].get("best_jac", 0) or 0)
    bottom = [(c, v) for c, v in rank if v.get("best_jac", 0.0) < 0.5][:8]
    gh_rows = "".join(
        ("<tr><td class='lbl'>%s</td><td>是</td><td>%.3f</td><td>%s</td></tr>") % (
            c, per[c].get("best_jac") or 0.0, "、".join(per[c].get("hit_groups") or []))
        for c in strict_hits)
    gh_low = "".join(
        ("<tr><td class='lbl'>" + c + "</td><td>否</td><td>%.3f</td><td>"
         + (v.get("best_group") or "—") + "</td><td>" + "、".join(v.get("hit_groups") or [])
         + ("（盲区）" if not v.get("hit_groups") else "") + "</td></tr>") % (v.get("best_jac") or 0.0,)
        for c, v in bottom)
    def _num(x):
        return "—" if x is None else str(x)

    kpi = (
        "<div class='kpi'>"
        + "<div><b>" + _fmt(profile.get("f1_mean")) + "</b>F1 均值</div>"
        + "<div><b>" + _num(gh.get("strict_hits")) + "/" + _num(profile.get("cases")) + "</b>整组 strict 命中</div>"
        + "<div><b>" + _num(gh.get("tau_hits")) + "/" + _num(profile.get("cases")) + "</b>整组 Jac≥τ</div>"
        + "<div><b>" + _fmt(gh.get("best_jac_mean")) + "</b>best-Jaccard 均值</div>"
        + "<div><b>" + _num(profile.get("cases")) + "</b>评分案数</div>"
        + "</div>\n"
    )
    blind_p = (
        "<h2>盲区与词表缺口（v20.2 基线 × SKILL.md）</h2>\n"
        + "<p>盲区案 <b>" + _num(profile.get("blind_count")) + "</b> / " + _num(profile.get("blind_total"))
        + "（取穴串拆后纯穴名词表零命中，或 best-J==0）。top 缺口穴名（词表未收录频次）：</p>\n"
        + "<table><thead><tr><th>缺失穴名</th><th>频次</th></tr></thead><tbody>"
        + gap_lines + "</tbody></table>\n"
    )
    gh_table = (
        "<h2>整组命中逐案（strict 命中）</h2>\n"
        + "<table><thead><tr><th>案号</th><th>strict</th><th>best-J</th><th>命中组</th></tr></thead>"
        + "<tbody>" + gh_rows + "</tbody></table>\n"
    )
    low_table = (
        "<h2>best-J 偏低案（&lt;0.5，盲区为主）</h2>\n"
        + "<table><thead><tr><th>案号</th><th>strict</th><th>best-J</th><th>best-group</th><th>命中组</th></tr></thead>"
        + "<tbody>" + gh_low + "</tbody></table>\n"
    )
    doc = (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>v20.2 基线能力画像（离线）</title>\n'
        "<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;max-width:880px;"
        "margin:2rem auto;padding:0 1rem;color:#1a1a2e;line-height:1.6}"
        ".banner{background:#fff3cd;border:1px solid #f1c40f;border-radius:8px;padding:.75rem;"
        "margin-bottom:1.5rem;font-size:.9rem}h1{font-size:1.4rem}h2{font-size:1.1rem;margin-top:1.5rem}"
        "table{border-collapse:collapse;width:100%;margin:1rem 0}th,td{border:1px solid #d0d0d0;"
        "padding:.4rem .6rem;text-align:left}th{background:#f5f5f7}.lbl{font-weight:600}"
        ".kpi{display:flex;gap:1rem;flex-wrap:wrap}.kpi>div{flex:1;min-width:120px;background:#f7f7f9;"
        "border:1px solid #e0e0e0;border-radius:8px;padding:.8rem;text-align:center}"
        ".kpi b{font-size:1.5rem;display:block}footer{margin-top:2rem;padding-top:1rem;"
        "border-top:2px solid #f1c40f;font-size:.8rem;color:#555}</style></head><body>\n"
        + '<div class="banner">⚠ ' + DISCLAIMER + "</div>\n"
        + "<h1>v20.2 基线能力画像（研究口径数字底稿）</h1>\n"
        + "<p>口径：" + profile.get("scorer", "") + "；τ=" + str(profile.get("tau")) + "</p>\n"
        + kpi
        + blind_p
        + gh_table
        + low_table
        + "<footer>" + DISCLAIMER + "</footer>\n"
        + "</body></html>"
    )
    io.open(out_path, "w", encoding="utf-8", newline="\n").write(doc)
    return out_path


def render_profile_html_multi(profiles: list[dict[str, Any]], labels: list[str],
                              out_path: str) -> str:
    """多列对比版能力画像：每列一档 Skill/runs（如 v20.2 vs v20.5），KPI 并排 + Δ 列。"""
    def _num(x):
        return "—" if x is None else str(x)

    def _kpi_row(name, key):
        vals = [p.get(key) for p in profiles]
        cells = "".join("<td>%s</td>" % _num(v) for v in vals)
        return "<tr><td class='lbl'>%s</td>%s</tr>" % (name, cells)

    gh_aggs = [p.get("group_hit", {}) for p in profiles]
    head = "".join("<th>%s</th>" % l for l in labels)
    kpi_table = (
        "<table><thead><tr><th>KPI</th>%s</tr></thead><tbody>" % head
        + _kpi_row("F1 均值", "f1_mean")
        + "<tr><td class='lbl'>整组 strict</td>"
        + "".join("<td>%s/%s</td>" % (g.get("strict_hits", 0), _num(p.get("cases")))
                  for p, g in zip(profiles, gh_aggs)) + "</tr>"
        + "<tr><td class='lbl'>整组 Jac≥τ</td>"
        + "".join("<td>%s/%s</td>" % (g.get("tau_hits", 0), _num(p.get("cases")))
                  for p, g in zip(profiles, gh_aggs)) + "</tr>"
        + "<tr><td class='lbl'>best-Jaccard 均值</td>"
        + "".join("<td>%s</td>" % _fmt(g.get("best_jac_mean"))
                  for g in gh_aggs) + "</tr>"
        + "<tr><td class='lbl'>评分案数</td>"
        + "".join("<td>%s</td>" % _num(p.get("cases")) for p in profiles) + "</tr>"
        + "</tbody></table>"
    )
    # Δ 列（相对首档）
    delta_rows = []
    if len(profiles) >= 2:
        def _d(a, b, better_high=True):
            if a is None or b is None:
                return "—"
            diff = b - a
            arrow = "↑" if (diff > 0) == better_high else "↓"
            return "%s%.4f" % (arrow, abs(diff))
        for name, k in (("F1 均值", "f1_mean"), ("best-Jaccard 均值", "best_jac_mean")):
            row = "<tr><td class='lbl'>Δ " + name + "</td>"
            row += "<td>基准</td>"
            for p in profiles[1:]:
                base = (profiles[0].get(k) if k == "f1_mean"
                        else profiles[0].get("group_hit", {}).get("best_jac_mean"))
                cur = (p.get(k) if k == "f1_mean" else p.get("group_hit", {}).get("best_jac_mean"))
                row += "<td>%s</td>" % _d(base, cur)
            row += "</tr>"
            delta_rows.append(row)
    delta_table = ("<table><thead><tr><th></th>%s</tr></thead><tbody>%s</tbody></table>"
                   % (head, "".join(delta_rows))) if delta_rows else ""
    # 各档盲区 + 缺口 top 并排
    blind_cells = "".join(
        ("<td>盲区 <b>%s</b>/%s；top 缺口：%s</td>") % (
            _num(p.get("blind_count")), _num(p.get("blind_total")),
            "、".join("%s×%d" % (n, k) for n, k in p["gap_top"][:5]) or "—")
        for p in profiles)
    doc = (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>能力画像多列对比（离线）</title>\n'
        "<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;max-width:960px;"
        "margin:2rem auto;padding:0 1rem;color:#1a1a2e;line-height:1.6}"
        ".banner{background:#fff3cd;border:1px solid #f1c40f;border-radius:8px;padding:.75rem;"
        "margin-bottom:1.5rem;font-size:.9rem}h1{font-size:1.4rem}h2{font-size:1.1rem;margin-top:1.5rem}"
        "table{border-collapse:collapse;width:100%;margin:1rem 0}th,td{border:1px solid #d0d0d0;"
        "padding:.4rem .6rem;text-align:left}th{background:#f5f5f7}.lbl{font-weight:600}"
        "footer{margin-top:2rem;padding-top:1rem;border-top:2px solid #f1c40f;font-size:.8rem;color:#555}"
        "</style></head><body>\n"
        + '<div class="banner">⚠ ' + DISCLAIMER + "</div>\n"
        + "<h1>Skill 能力画像多列对比（研究口径数字底稿）</h1>\n"
        + "<p>各档：%s。口径（首档）：" + profiles[0].get("scorer", "") + "；τ="
        + str(profiles[0].get("tau")) + "</p>\n"
        + "<h2>KPI 并排</h2>\n" + kpi_table + "\n"
        + "<h2>相对基准（首档）Δ</h2>\n" + (delta_table or "<p>（单列无 Δ）</p>") + "\n"
        + "<h2>盲区与词表缺口（逐档）</h2>\n"
        + "<table><thead><tr><th>档位</th>" + "".join("<th>%s</th>" % l for l in labels) + "</tr></thead>"
        + "<tr><td class='lbl'>明细</td>" + blind_cells + "</tr></table>\n"
        + "<footer>" + DISCLAIMER + "</footer>\n"
        + "</body></html>"
    )
    io.open(out_path, "w", encoding="utf-8", newline="\n").write(doc)
    return out_path


def _fmt(x: Any) -> str:
    return "—" if x is None else ("%.4f" % x if isinstance(x, float) else str(x))


__all__ = ["capability_profile", "render_profile_html", "render_profile_html_multi", "gap_top"]
