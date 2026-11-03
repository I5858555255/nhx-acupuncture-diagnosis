"""盲区案对照表测试（合成 fixture，不触 86 案、不补数据）。"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from nhx import domain, blind_cases  # noqa: E402


def _mk_runs(dir_, recs):
    os.makedirs(dir_, exist_ok=True)
    for cid, rec in recs.items():
        json.dump(rec, open(os.path.join(dir_, cid + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False)


def _pool():
    """知识池：规则行含 合谷/太冲；非规则行提到 水泉（strict 模式下不命中）。"""
    return [
        domain.KnowledgeItem(knowledge_id="ki_L5", body="M2-03 合谷配太冲（主穴）",
                             point_names=["合谷", "太冲"], source_path="SKILL.md",
                             source_locator="L5"),
        domain.KnowledgeItem(knowledge_id="ki_L9", body="患者自述水泉穴酸胀",
                             point_names=["水泉"], source_path="SKILL.md",
                             source_locator="L9"),
    ]


def test_blind_case_report_c0_miss(tmp_path):
    """C0 主穴组取穴 委中（词表无）→ 盲区案，标注缺失穴。"""
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["委中"]},
                  "a_02": {"case_id": "a_02", "status": "OK", "主穴": ["合谷", "太冲"]}})
    gold = {"a_01": {"委中", "承山"}, "a_02": {"合谷", "太冲"}}
    rep = blind_cases.blind_case_report(d, _pool(), gold, strict=False)
    assert rep["total"] == 2
    # a_02 的 合谷/太冲 在词表命中 → 非盲区；a_01 委中 缺 → 盲区
    by_id = {c["case_id"]: c for c in rep["cases"]}
    assert by_id["a_01"]["is_blind"] and "委中" in by_id["a_01"]["missing"]
    assert not by_id["a_02"]["is_blind"]
    assert rep["blind_count"] == 1


def test_blind_split_points_strips_note():
    """拆并列 + 剥注解：'头维+率谷(双侧)' → {头维,率谷}。"""
    pure, missing = blind_cases._missing_points(["头维+率谷(双侧)"], _pool(), strict=False)
    assert pure == {"头维", "率谷"}


def test_strict_mode_filters_mention_lines(tmp_path):
    """strict 模式：仅'顺带提到'的非规则行不算命中 → 水泉 在 strict 下缺失。"""
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉"]}})
    # loose：水泉 在词表（ki_L9）→ 命中
    rep_loose = blind_cases.blind_case_report(d, _pool(), {"a_01": {"水泉"}}, strict=False)
    assert not rep_loose["cases"][0]["is_blind"]
    # strict：ki_L9 body 无规则指示词 → 水泉 不算命中 → 盲区
    rep_strict = blind_cases.blind_case_report(d, _pool(), {"a_01": {"水泉"}}, strict=True)
    assert rep_strict["cases"][0]["is_blind"]
    assert "水泉" in rep_strict["cases"][0]["missing"]


def test_render_blind_md(tmp_path):
    """render_blind_md 产出 Markdown 表（含盲区案 + 缺失穴名 + 计数）。"""
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["委中"]},
                  "a_02": {"case_id": "a_02", "status": "OK", "主穴": ["合谷", "太冲"]}})
    rep = blind_cases.blind_case_report(d, _pool(),
                                         {"a_01": {"委中", "承山"}, "a_02": {"合谷", "太冲"}},
                                         strict=False)
    out = str(tmp_path / "blind.md")
    blind_cases.render_blind_md(rep, out)
    txt = open(out, encoding="utf-8").read()
    assert "盲区案对照表" in txt
    assert "a_01" in txt and "委中" in txt
    assert "盲区案数：1" in txt


def test_render_blind_html_section_embed(tmp_path):
    """_render_blind_html_section 把盲区对照表渲染成 HTML 审计段（含盲区案 + 缺失穴名）。"""
    from nhx import workbench
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["委中"]},
                  "a_02": {"case_id": "a_02", "status": "OK", "主穴": ["合谷", "太冲"]}})
    gold = {"a_01": {"委中", "承山"}, "a_02": {"合谷", "太冲"}}
    rep = blind_cases.blind_case_report(d, _pool(), gold, strict=False)
    sec = workbench._render_blind_html_section(rep)
    assert "盲区案对照表" in sec
    assert "a_01" in sec and "委中" in sec
    rep_all = blind_cases.blind_case_report(d, _pool(), {"a_02": {"合谷", "太冲"}}, strict=False)
    assert workbench._render_blind_html_section(rep_all) == ""
