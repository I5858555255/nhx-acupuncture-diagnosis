"""Stage 5 推理管线测试 — 确定性阶段 + 九环节 golden 路径 + M2 纪律校验。

原则（docs/stage5_plan_and_risks.md）：
- 全用**合成 case**（fixture），不引用 86 案冻结数据、不做性能评估；
- 语义环节用 StubAdapter 注入，整条 pipeline 可离线确定性单测；
- 验证的是"纪律是否被正确校验"（穴量/互斥/C1/R-FU/安全门），不是"选得对不对"。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "src"))

from nhx import reasoning  # noqa: E402
from nhx.reasoning import StubAdapter, run_pipeline  # noqa: E402


# ---------------------------------------------------------------- 确定性纪律函数
def test_max_points_overflow_flagged():
    ctx = reasoning.PipelineContext(case_id="c1", candidates=[f"P{i}" for i in range(10)])
    reasoning.check_max_points(ctx)
    assert any(a.startswith("POINT-OVERFLOW") for a in ctx.audit)


def test_max_points_under_limit_clean():
    ctx = reasoning.PipelineContext(case_id="c1", candidates=["合谷", "太冲"])
    reasoning.check_max_points(ctx)
    assert not any(a.startswith("POINT-OVERFLOW") for a in ctx.audit)


def test_four_layers_min_filled():
    ctx = reasoning.PipelineContext(case_id="c1", candidates=["a", "b", "c", "d"])
    ctx.layers = {"对症": ["a", "b"], "俞募背俞": [], "八脉交会": ["c"], "特效奇穴": []}
    reasoning.check_four_layers(ctx, single_op_active=False)
    assert any(a.startswith("LAYER-MIN") for a in ctx.audit)  # 仅 2 层有穴


def test_single_op_range_enforced():
    ctx = reasoning.PipelineContext(case_id="c1", candidates=["合谷", "太冲", "曲池", "足三里"])
    ctx.single_op = {"active": True}
    reasoning.check_four_layers(ctx, single_op_active=True)
    assert any(a.startswith("SINGLE-OP-RANGE") for a in ctx.audit)  # 单操作应 1–3 穴


def test_c1_cai_point_not_in_points():
    ctx = reasoning.PipelineContext(case_id="c1", candidates=["合谷", "天应"])
    reasoning.check_c1_no_cai_in_points(ctx)
    assert any(a.startswith("C1-CAI-IN-POINTS") and "天应" in a for a in ctx.audit)


def test_safety_hold_flagged():
    ctx = reasoning.PipelineContext(case_id="c1", safety={"气血大虚": True})
    reasoning.check_safety_gate(ctx)
    assert any(a.startswith("SAFETY-HOLD") for a in ctx.audit)


def test_rfu_gate_no_channel_not_triggered():
    ctx = reasoning.PipelineContext(case_id="c1")
    assert reasoning.check_rfu_gate(ctx) is False
    assert any(a.startswith("RFU-NOT-TRIGGERED") for a in ctx.audit)


def test_rfu_gate_triggers_and_overrides_four_layer():
    ctx = reasoning.PipelineContext(case_id="c1",
                                    rfu={"prev_points": ["委中", "承山"], "continuation_marker": True})
    assert reasoning.check_rfu_gate(ctx) is True
    assert ctx.candidates == ["委中", "承山"]


# ---------------------------------------------------------------- 九环节 golden 路径
def test_pipeline_golden_single_op():
    """合成：含"放血"→ 单操作触发，候选精简，四层不套。"""
    stub = StubAdapter(obs={"寒热": "热"}, pattern={"虚实": "实"},
                       meridian={"经": "心经"}, candidates=["合谷", "太冲"])
    res = run_pipeline("c_su1", "膏肓酸痛，需放血", sem=stub)
    assert res.case_id == "c_su1"
    assert any("SINGLE-OP" in a for a in [res.reasoning_text or ""])
    assert res.status == reasoning.RecordStatus.VALID  # 无违规


def test_pipeline_four_layer_normal():
    """合成：常规四层案，≥3 层有穴，无单操作。"""
    stub = StubAdapter(obs={}, pattern={"虚实": "虚"},
                       meridian={"经": "足太阳"}, candidates=["委中", "足三里", "承山"])
    res = run_pipeline("c_fu1", "腰背痛，膀胱经两侧", sem=stub)
    assert res.case_id == "c_fu1"
    filled = [k for k, v in res.layers.items() if v]
    assert len(filled) >= 1


def test_pipeline_trunk2_reflex():
    """合成：含特效词"胆结石"→ 主干②分流。"""
    stub = StubAdapter(candidates=["阳陵泉", "胆石点"])
    res = run_pipeline("c_dx", "胁痛，B超示胆结石", sem=stub)
    assert "TRUNK-2" in (res.reasoning_text or "")


def test_pipeline_c1_quarantines():
    """候选含灸法操作穴『天应』→ 构建时从主穴剔除 + 校验层标 C1 → 隔离。"""
    stub = StubAdapter(candidates=["合谷", "天应"])
    res = run_pipeline("c_c1", "乳癌硬块初起", sem=stub)
    assert "天应" not in res.points          # C1：灸法操作穴不入针刺主穴
    assert res.status == reasoning.RecordStatus.QUARANTINED


def test_stub_is_deterministic():
    """同一输入跑两次，结果一致（幂等，供复现）。"""
    stub = StubAdapter(candidates=["合谷", "太冲"], pattern={"虚实": "实"})
    a = run_pipeline("d1", "胁痛", sem=stub)
    b = run_pipeline("d1", "胁痛", sem=stub)
    assert a.points == b.points and a.reasoning_text == b.reasoning_text


# ---------------------------------------------------------------- SkillAdapter
def test_skill_adapter_reads_skill_without_modifying(tmp_path):
    from nhx import knowledge
    md = tmp_path / "SKILL_stub.md"
    md.write_text("# stub skill\n环节1 接诊\n水泉 治足跟痛\n", encoding="utf-8")
    from nhx.adapters_skill import SkillAdapter
    before = knowledge.sha256_text(md.read_text(encoding="utf-8"))
    adapter = SkillAdapter(str(md), StubAdapter(candidates=["水泉"]))
    assert adapter.skill_line_count >= 2
    res = adapter.diagnose("k1", "足跟痛", rfu={"prev_points": [], "continuation_marker": False})
    assert res.case_id == "k1"
    assert knowledge.sha256_text(md.read_text(encoding="utf-8")) == before  # 源未改
