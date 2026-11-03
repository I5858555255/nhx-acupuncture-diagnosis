"""Stage 7 研究工作台测试 — 合成 fixture（不引用 86 案做调参）。

验证：
- compare_runs 多档并排指标正确（委托 Stage 6 口径，不回灌调参）；
- 误差分布 exact/over/under/mixed 计数正确；
- case_evidence_trace 三段式（结论→证据→来源定位），缺段显式标注；
- render_html_report 自包含、含"非临床"免责声明、确定性（同输入同输出）。
"""
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "src"))

from nhx import domain, workbench  # noqa: E402


def _mk_runs(dir, cases):
    os.makedirs(dir, exist_ok=True)
    for cid, rec in cases.items():
        json.dump(rec, open(os.path.join(dir, cid + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False)


# ---------------------------------------------------------------- 多档对比
def test_compare_runs_two_labels(tmp_path):
    d1, d2 = str(tmp_path / "A"), str(tmp_path / "B")
    _mk_runs(d1, {"a_01": {"case_id": "a_01", "status": "OK", "model": "stubA",
                            "主穴": ["合谷", "太冲"]}})
    _mk_runs(d2, {"a_01": {"case_id": "a_01", "status": "OK", "model": "stubB",
                            "主穴": ["合谷", "太冲", "曲池"]}})
    gold = {"a_01": {"合谷", "太冲", "曲池"}}
    cmp = workbench.compare_runs({"A": d1, "B": d2}, gold)
    assert cmp["columns"] == ["A", "B"]
    # B 整组命中（F1=1.0、exact_rate=1.0）；A 漏曲池（under，F1=0.8）
    assert cmp["rows"]["B"]["f1_mean"] == pytest.approx(1.0, abs=1e-9)
    assert cmp["rows"]["B"]["exact_rate"] == pytest.approx(1.0)
    assert cmp["rows"]["A"]["f1_mean"] == pytest.approx(0.8, abs=1e-9)
    assert cmp["rows"]["A"]["error_mix"]["under"] >= 1
    assert cmp["rows"]["B"]["error_mix"]["exact"] == 1


def test_compare_runs_group_hit_column(tmp_path):
    """对比表须含 group-hit（strict/tau/bestJ）三列数据。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉", "大陵"]}})
    cmp = workbench.compare_runs({"A": d}, {"a_01": {"水泉", "大陵"}})
    gh = cmp["rows"]["A"]["group_hit"]
    assert gh["strict"] == 1 and gh["tau_hits"] == 1
    assert gh["best_jac_mean"] == pytest.approx(1.0)
    assert gh["tau"] == 0.9


def test_compare_runs_unique_labels_same_parent(tmp_path):
    """同父目录多档（runs / runs_deepseek）须保留为独立列（防 basename 去重 bug）。"""
    d_a, d_b = str(tmp_path / "P" / "runs"), str(tmp_path / "P" / "runs_deepseek")
    _mk_runs(d_a, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉"]}})
    _mk_runs(d_b, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["委中"]}})
    # 两档 label 都用同 basename 'runs'/'runs_deepseek' 的父目录做 label 会撞 → 用带序号兜底
    cmp = workbench.compare_runs({"P/runs": d_a, "P/runs_deepseek": d_b},
                                  {"a_01": {"水泉"}})
    assert len(cmp["columns"]) == 2  # 不因同 basename 被 dict 去重


def test_render_html_includes_group_hit_columns(tmp_path):
    """HTML 表头须含 group-hit 三列标题（与研究边界声明并存）。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉"]}})
    cmp = workbench.compare_runs({"A": d}, {"a_01": {"水泉"}})
    tr = [workbench.case_evidence_trace("a_01", d, None)]
    out = str(tmp_path / "r.html")
    workbench.render_html_report(cmp, tr, out)
    html = open(out, encoding="utf-8").read()
    assert "整组 strict 命中" in html and "Jac≥τ 命中" in html
    assert "非临床" in html  # 研究边界声明保留


def test_filter_by_f1_range_and_sort(tmp_path):
    """F1 区间过滤 + 排序（纯函数，CLI/UI 复用）。"""
    f1 = {"a_01": 0.2, "a_02": 0.8, "a_03": 0.5}
    traces = [
        workbench.case_evidence_trace(c, str(tmp_path), None) for c in f1
    ] if False else [
        {"case_id": c, "conclusion": {"points": []}, "evidence": [], "evidence_present": False,
         "note": ""} for c in f1
    ]
    # 过滤：仅 [0.4, 0.9]
    kept = workbench.filter_by_f1_range(traces, f1, min_f1=0.4, max_f1=0.9)
    assert {t["case_id"] for t in kept} == {"a_02", "a_03"}
    # 排序：f1_asc=最差在前
    asc = workbench.sort_traces(traces, f1, "asc")
    assert [t["case_id"] for t in asc] == ["a_01", "a_03", "a_02"]
    desc = workbench.sort_traces(traces, f1, "desc")
    assert [t["case_id"] for t in desc] == ["a_02", "a_03", "a_01"]
    # 缺 f1 的排末尾（asc）
    mixed = traces + [{"case_id": "a_99", "conclusion": {"points": []},
                        "evidence": [], "evidence_present": False, "note": ""}]
    asc2 = workbench.sort_traces(mixed, f1, "asc")
    assert asc2[-1]["case_id"] == "a_99"


def test_evidence_backfill_with_knowledge_pool(tmp_path):
    """evidence 回填：知识池 point_names 与 runs 案 points 命中 → 关联来源定位。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷", "太冲"]}})
    # 知识池：两条知识分别提及 合谷 / 太冲
    k1 = domain.KnowledgeItem(knowledge_id="ki_L10", body="M2-03 合谷配太冲开四关",
                              point_names=["合谷", "太冲"], source_path="SKILL.md",
                              source_locator="L10")
    k2 = domain.KnowledgeItem(knowledge_id="ki_L20", body="其他条文（不命中）",
                              point_names=["委中"], source_path="SKILL.md",
                              source_locator="L20")
    tr = workbench.case_evidence_trace("a_01", d, [k1, k2])
    assert tr["evidence_present"]
    assert tr["evidence"][0]["knowledge_id"] == "ki_L10"
    assert tr["evidence"][0]["source_locator"] == "L10"
    # 并列穴拆分：主穴 "合谷+太冲" 也应命中 k1
    _mk_runs(d, {"a_02": {"case_id": "a_02", "status": "OK", "主穴": ["合谷+太冲"]}})
    tr2 = workbench.case_evidence_trace("a_02", d, [k1])
    assert tr2["evidence_present"]
    assert any(r["knowledge_id"] == "ki_L10" for r in tr2["evidence"])


def test_evidence_strict_rule_line(tmp_path):
    """严格口径：仅规则行（含 M2/主穴/取 等强指示词）命中；仅"顺带提到"的行不回填。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷"]}})
    # 规则行：body 含 M2 + 合谷 → strict 命中
    k_rule = domain.KnowledgeItem(knowledge_id="ki_L5", body="M2-03 合谷配太冲开四关（主穴）",
                                  point_names=["合谷", "太冲"], source_path="SKILL.md",
                                  source_locator="L5")
    # 顺带行：body 仅提到"合谷"且无规则指示词 → strict 不命中
    k_mention = domain.KnowledgeItem(knowledge_id="ki_L9", body="患者自述合谷穴按压酸胀",
                                    point_names=["合谷"], source_path="SKILL.md",
                                    source_locator="L9")
    # loose：两行都命中
    tr_loose = workbench.case_evidence_trace("a_01", d, [k_rule, k_mention], strict=False)
    assert tr_loose["evidence_present"] and len(tr_loose["evidence"]) == 2
    # strict：仅规则行命中
    tr_strict = workbench.case_evidence_trace("a_01", d, [k_rule, k_mention], strict=True)
    assert tr_strict["evidence_present"]
    ids = [r["knowledge_id"] for r in tr_strict["evidence"]]
    assert "ki_L5" in ids and "ki_L9" not in ids
    assert "严格规则行口径" in tr_strict["note"]


def test_evidence_strip_paren_note(tmp_path):
    """带定位注解的取穴串（'头维+率谷(双侧)'）剥注解后按纯穴名匹配。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_02": {"case_id": "a_02", "status": "OK", "主穴": ["头维+率谷(双侧)"]}})
    k = domain.KnowledgeItem(knowledge_id="ki_L3", body="M2 头维取穴（主穴）",
                            point_names=["头维", "率谷"], source_path="SKILL.md",
                            source_locator="L3")
    tr = workbench.case_evidence_trace("a_02", d, [k], strict=False)
    assert tr["evidence_present"]
    # 剥注解后 '头维'/'率谷' 命中 k 的 point_names
    assert tr["evidence"][0]["knowledge_id"] == "ki_L3"


def test_group_hit_detail_backfill_and_blind_note(tmp_path):
    """group_hit 逐案明细回填 trace['group_hit']；盲区案显式标 C0 未命中 gold。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷", "太冲"]}})
    # 模拟 evaluation.group_hit 的本案明细：C0 未命中 gold，best_jac=0.5
    gh_detail = {"best_jac": 0.5, "strict": False, "tau_hit": False,
                  "best_group": "C0_main", "hit_groups": [],
                  "group_jacs": {"C0_main": 0.5},
                  "pool_sizes": {"C0_main": 2}}
    tr = workbench.case_evidence_trace("a_01", d, None, strict=False,
                                        group_hit_detail=gh_detail)
    assert tr["group_hit"]["best_jac"] == 0.5
    assert tr["group_hit"]["hit_groups"] == []
    assert "盲区案" in tr["group_hit"]["note"]
    assert "C0_main" in tr["group_hit"]["note"]
    # 命中案
    gh_hit = dict(gh_detail)
    gh_hit.update({"strict": True, "hit_groups": ["C0_main"],
                    "note": "整组命中：候选组 C0_main == gold"})
    tr2 = workbench.case_evidence_trace("a_01", d, None, strict=False,
                                        group_hit_detail=gh_hit)
    assert tr2["group_hit"]["strict"] is True
    assert "整组命中" in tr2["group_hit"]["note"]


def test_group_hit_detail_none_gives_null(tmp_path):
    """未提供 group_hit_detail 时 trace['group_hit'] 为 None（不强制）。"""
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷"]}})
    tr = workbench.case_evidence_trace("a_01", d, None)
    assert tr["group_hit"] is None


def test_compare_runs_missing_runs_registered(tmp_path):
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷"]}})
    cmp = workbench.compare_runs({"A": d}, {"a_01": {"合谷"}, "b_02": {"委中"}})
    assert cmp["rows"]["A"]["missing_runs"] == 1  # b_02 缺


# ---------------------------------------------------------------- 证据链
def test_evidence_trace_three_segments(tmp_path):
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "model": "stub",
                            "主穴": ["水泉", "大陵"],
                            "主穴分层": {"对症": "水泉、大陵", "八脉交会": ""},
                            "推理要点": "RFU-NOT-TRIGGERED | TRUNK-1 未命中特效词"}})
    kitems = [
        domain.KnowledgeItem(knowledge_id="ki_L1863", body="水泉 治脚后跟痛",
                             source_path="references/针灸篇-知识条目整理.md",
                             source_locator="L1863", point_names=["水泉"]),
        domain.KnowledgeItem(knowledge_id="ki_L2012", body="大陵 心包实症",
                             source_path="references/针灸篇-知识条目整理.md",
                             source_locator="L2012", point_names=["大陵"]),
    ]
    t = workbench.case_evidence_trace("a_01", d, kitems)
    # 结论段
    assert t["conclusion"]["points"] == ["水泉", "大陵"]
    assert "RFU-NOT-TRIGGERED" in t["conclusion"]["audit"]
    # 证据段：point_names 与本案 points 交集 → 两条命中
    assert t["evidence_present"] is True
    ids = {r["knowledge_id"] for r in t["evidence"]}
    assert ids == {"ki_L1863", "ki_L2012"}
    # 来源定位段
    assert all(r["source_locator"] for r in t["evidence"])


def test_evidence_trace_missing_segment_labeled(tmp_path):
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉"]}})
    t = workbench.case_evidence_trace("a_01", d, None)  # 未提供 knowledge 池
    assert t["evidence_present"] is False
    assert "未提供" in t["note"]


# ---------------------------------------------------------------- HTML 离线
def test_render_html_disclaimer_and_offline(tmp_path):
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉", "大陵"]}})
    gold = {"a_01": {"水泉", "大陵"}}
    cmp = workbench.compare_runs({"A": d}, gold)
    traces = [workbench.case_evidence_trace("a_01", d, None)]
    out = str(tmp_path / "report.html")
    workbench.render_html_report(cmp, traces, out)
    html = open(out, encoding="utf-8").read()
    # 研究边界免责声明必在
    assert "非临床" in html
    assert "非可执行针刺医嘱" in html
    # 自包含：无外链资源（无 http://、无 <link / <script src）
    assert "http://" not in html and "src=" not in html
    # 数据内联
    assert 'id="payload"' in html


def test_render_html_deterministic(tmp_path):
    d = str(tmp_path / "A")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["水泉"]}})
    gold = {"a_01": {"水泉"}}
    cmp = workbench.compare_runs({"A": d}, gold)
    tr = [workbench.case_evidence_trace("a_01", d, None)]
    o1 = str(tmp_path / "r1.html")
    o2 = str(tmp_path / "r2.html")
    workbench.render_html_report(cmp, tr, o1)
    workbench.render_html_report(cmp, tr, o2)
    assert open(o1, encoding="utf-8").read() == open(o2, encoding="utf-8").read()
