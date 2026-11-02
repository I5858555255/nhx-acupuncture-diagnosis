"""Stage 6 评估协议隔离测试 — 全用合成 fixture（不引用 86 案冻结数据做调参）。

验证：
- score_run 委托 canonical_scorer 唯一口径（F1/Jac）；
- 缺 runs / 缺 gold 字段被显式登记（不静默）；
- 误差分类 exact/over/under/mixed；
- RunManifest 一次性写 + SHA-256 不可变（二次写同 run_id 哈希不同 → 抛错；相同 → 幂等）；
- 评估层不读源病例 / 不调参（只接受 runs_dir + gold）。
"""
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "src"))

from nhx import evaluation, domain  # noqa: E402


def _mk_runs(dir, cases):
    """cases: {cid: {主穴, model, status}}。"""
    os.makedirs(dir, exist_ok=True)
    for cid, rec in cases.items():
        json.dump(rec, open(os.path.join(dir, cid + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False)


# ---------------------------------------------------------------- 口径委托 + 评分
def test_score_run_delegates_to_canonical(tmp_path):
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {
        "a_01": {"case_id": "a_01", "status": "OK", "model": "stub",
                  "主穴": ["合谷", "太冲"]},
        "b_02": {"case_id": "b_02", "status": "OK", "model": "stub",
                  "主穴": ["委中", "足三里", "承山"]},
    })
    gold = {"a_01": {"合谷", "太冲", "曲池"}, "b_02": {"委中", "承山"}}
    res = evaluation.score_run(runs, gold)
    # 口径必是 canonical_scorer（不另造）
    assert "canonical_scorer" in res["scorer"]
    # a_01: pred {合谷,太冲} vs gold {合谷,太冲,曲池} → TP2 FN1 FP0
    a = res["per_case"]["a_01"]
    assert a["tp"] == 2 and a["fn"] == 1 and a["fp"] == 0
    assert a["f1"] == pytest.approx(0.8, abs=1e-9)  # TP2 FN1 FP0 → F1=0.8
    # b_02: pred {委中,足三里,承山} vs gold {委中,承山} → TP2 FP1 FN0
    b = res["per_case"]["b_02"]
    assert b["fp"] == 1 and b["fn"] == 0
    assert res["aggregate"]["cases_scored"] == 2
    # 误差分类
    assert evaluation.classify_error("a_01", a) == "under"
    assert evaluation.classify_error("b_02", b) == "over"


def test_score_run_missing_gold_field_registered(tmp_path):
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷"]}})
    res = evaluation.score_run(runs, {"a_01": set()})  # gold 空
    assert res["aggregate"]["missing_gold"] == ["a_01"]
    assert res["aggregate"]["cases_scored"] == 0


def test_score_run_missing_runs_registered(tmp_path):
    res = evaluation.score_run(str(tmp_path / "no_such_dir"), {"a_01": {"合谷"}})
    assert res["aggregate"]["missing_runs"] == ["a_01"]


def test_exact_hit_detected(tmp_path):
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"x_01": {"case_id": "x_01", "status": "OK", "主穴": ["水泉", "大陵"]}})
    res = evaluation.score_run(runs, {"x_01": {"水泉", "大陵"}})
    assert res["aggregate"]["exact_hits"] == 1
    assert res["aggregate"]["exact_rate"] == pytest.approx(1.0)
    assert evaluation.classify_error("x_01", res["per_case"]["x_01"]) == "exact"


# ---------------------------------------------------------------- 整组命中（group-hit）
def test_group_hit_strict_and_bestjac(tmp_path):
    """C0 主穴全集整组 == gold → strict 命中 + bestJ=1.0。"""
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"g_01": {"case_id": "g_01", "status": "OK",
                              "主穴": ["合谷", "太冲"],
                              "主穴分层": {"对症": "合谷、太冲", "八脉交会": ""}}})
    gh = evaluation.group_hit(runs, {"g_01": {"合谷", "太冲"}})
    assert gh["aggregate"]["strict_hits"] == 1
    assert gh["aggregate"]["tau_hits"] == 1
    assert gh["aggregate"]["best_jac_mean"] == pytest.approx(1.0)
    assert "best-subset" in gh["scorer"]  # 口径标注


def test_group_hit_bestjac_partial(tmp_path):
    """候选池里某组 Jaccard=0.5 → bestJ=0.5，不 strict。"""
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"g_02": {"case_id": "g_02", "status": "OK",
                              "主穴": ["委中", "承山"]}})
    gh = evaluation.group_hit(runs, {"g_02": {"委中", "承山", "水泉", "太冲"}})
    # 池仅 C0={委中,承山}：Jaccard({委中,承山},{委中,承山,水泉,太冲})=2/4=0.5
    assert gh["aggregate"]["strict_hits"] == 0
    assert gh["aggregate"]["best_jac_mean"] == pytest.approx(0.5)


def test_group_hit_multi_candidate_layers(tmp_path):
    """主穴分层多组 → 摊平候选池后 best-Jaccard 高于仅 C0（best-subset 语义验证）。
    不依赖 canonical_scorer 归一化正体（避免 Windows 中文路径加载坑），
    只验证"多组摊平"本身抬升 best-jac。"""
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"g_03": {"case_id": "g_03", "status": "OK",
                              "主穴": ["合谷"],
                              "主穴分层": {"对症": "合谷、太冲、曲池、足三里",
                                           "八脉交会": "外关、足临泣"}}})
    gh = evaluation.group_hit(runs, {"g_03": {"合谷", "太冲", "曲池", "足三里"}})
    # 仅 C0={合谷} 对 gold 4 穴 Jaccard=0.25；摊平后 C_对症 含 4 穴 → best-jac 抬升
    assert gh["aggregate"]["best_jac_mean"] > 0.25


# ---------------------------------------------------------------- manifest 不可变
def test_manifest_write_once_then_immutable(tmp_path):
    m = domain.RunManifest(run_id="rm_1", model="stub", skill_version="v20.2",
                           case_ids=["a_01"], output_hash="h1")
    out = str(tmp_path / "rm_1.json")
    h1 = evaluation.write_manifest(m, out)
    assert os.path.isfile(out + ".sha256")
    # 相同内容再写 → 幂等（哈希一致，不抛错）
    m2 = domain.RunManifest(run_id="rm_1", model="stub", skill_version="v20.2",
                           case_ids=["a_01"], output_hash="h1")
    h2 = evaluation.write_manifest(m2, out)
    assert h1 == h2
    # 篡改 output_hash 再写 → 不可变，抛错
    m3 = domain.RunManifest(run_id="rm_1", model="stub", skill_version="v20.2",
                           case_ids=["a_01"], output_hash="h_TAMPERED")
    with pytest.raises(ValueError):
        evaluation.write_manifest(m3, out)


def test_manifest_from_score_roundtrip(tmp_path):
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"a_01": {"case_id": "a_01", "status": "OK", "model": "stub",
                             "主穴": ["合谷"]}})
    res = evaluation.score_run(runs, {"a_01": {"合谷", "太冲"}})
    m = evaluation.manifest_from_score(res, run_id="rm_sc1", model="stub",
                                      skill_version="v20.2", case_ids=list(res["per_case"]))
    assert m.run_id == "rm_sc1"
    assert m.case_ids == ["a_01"]
    assert m.output_hash and len(m.output_hash) == 64
    out = str(tmp_path / "rm_sc1.json")
    h = evaluation.write_manifest(m, out)
    assert len(h) == 64


# ---------------------------------------------------------------- 隔离边界（不读源病例）
def test_evaluation_layer_does_not_touch_source_cases(tmp_path, monkeypatch):
    """评估层只接受 runs_dir + gold；canonical_scorer 加载失败时显式抛错（不静默换口径）。"""
    runs = str(tmp_path / "runs")
    _mk_runs(runs, {"a_01": {"case_id": "a_01", "status": "OK", "主穴": ["合谷"]}})

    def _boom(root=None):
        raise FileNotFoundError("canonical_scorer 被故意移除（测试隔离边界）")

    monkeypatch.setattr(evaluation, "_load_canonical_scorer", _boom)
    with pytest.raises(FileNotFoundError):
        evaluation.score_run(runs, {"a_01": {"合谷"}})
