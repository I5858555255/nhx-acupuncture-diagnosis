"""能力画像单页测试（合成 fixture，不触 86 案、不补数据）。"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from nhx import domain, capability_profile  # noqa: E402


def _mk_runs(dir_, recs):
    os.makedirs(dir_, exist_ok=True)
    for cid, rec in recs.items():
        json.dump(rec, open(os.path.join(dir_, cid + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False)


def test_capability_profile_shape(tmp_path):
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷", "太冲"]},
                  "a_02": {"case_id": "a_02", "status": "OK", "主穴": ["委中"]}})
    gold = {"a_01": {"合谷", "太冲"}, "a_02": {"委中", "承山"}}
    p = capability_profile.capability_profile(d, gold, repo_root=str(tmp_path),
                                              pool=[], tau=0.9)
    for key in ("f1_mean", "exact_rate", "cases", "group_hit", "blind_count", "gap_top"):
        assert key in p, "缺字段 %s" % key
    assert p["cases"] == 2
    # a_02 取穴委中 词表无 → 盲区；gap_top 应含 委中（若 pool 有其它词则缺失）
    blind_ids = [c for c in p.get("per_case_gh", {}) if True]
    # group_hit 逐案在
    assert p["group_hit"]["cases"] == 2


def test_render_profile_html_offline(tmp_path):
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷", "太冲"]}})
    p = capability_profile.capability_profile(d, {"a_01": {"合谷", "太冲"}},
                                              repo_root=str(tmp_path), pool=[], tau=0.9)
    out = str(tmp_path / "profile.html")
    capability_profile.render_profile_html(p, out)
    html = open(out, encoding="utf-8").read()
    assert "v20.2 基线能力画像" in html
    assert "非临床诊断" in html
    assert "http://" not in html and "src=" not in html
    # KPI 区 + 盲区段 + group-hit 逐案段
    assert "盲区与词表缺口" in html and "整组命中逐案" in html


def test_render_profile_html_multi_columns(tmp_path):
    """多列对比：v20.2 vs v20.5 两列 + Δ 列 + 标签（合成 fixture）。"""
    d1 = str(tmp_path / "r1"); d2 = str(tmp_path / "r2")
    _mk_runs(d1, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷", "太冲"]}})
    _mk_runs(d2, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷", "太冲", "委中"]}})
    gold = {"a_01": {"合谷", "太冲"}}
    p1 = capability_profile.capability_profile(d1, gold, repo_root=str(tmp_path), pool=[], tau=0.9)
    p2 = capability_profile.capability_profile(d2, gold, repo_root=str(tmp_path), pool=[], tau=0.9)
    out = str(tmp_path / "multi.html")
    capability_profile.render_profile_html_multi([p1, p2], ["colA", "colB"], out)
    html = open(out, encoding="utf-8").read()
    assert "能力画像多列对比" in html
    assert "colA" in html and "colB" in html
    assert "相对基准" in html or "Δ" in html
    assert "http://" not in html and "src=" not in html


def test_gap_top_counter(tmp_path):
    """gap_top：缺失穴名频次聚合（盲区案取穴里词表未收录的穴）。"""
    d = str(tmp_path / "runs")
    _mk_runs(d, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["委中", "承山"]},
                  "a_02": {"case_id": "a_02", "status": "OK", "主穴": ["委中"]}})
    gold = {"a_01": {"委中", "承山"}, "a_02": {"委中"}}
    p = capability_profile.capability_profile(d, gold, repo_root=str(tmp_path), pool=[], top_n=5)
    # 两案取穴都是 委中/承山，词表空 → 缺失穴名 委中×2、承山×1
    gaps = dict(p["gap_top"])
    assert gaps.get("委中") == 2
    assert gaps.get("承山") == 1
