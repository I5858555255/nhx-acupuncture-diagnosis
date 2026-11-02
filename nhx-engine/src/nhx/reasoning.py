"""推理管线：九环节 orchestrator + 确定性校验（LLM 仅语义环节，可单测）。

设计（见 docs/stage5_plan_and_risks.md）：
- 9 环节 = SKILL.md L71–125 的执行契约。
- 确定性阶段（信息检查/特效反查/闸门校验/组装/安全门）无 LLM，全可单测；
- 语义阶段（望闻切抽取/辨证/选经）经 SemanticAdapter 注入，测试用 StubAdapter。
- 不重写选穴规则——规则真源是 SKILL.md；本层只做"环节编排 + 结果组装 + 纪律校验"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from .domain import ReasoningResult, RecordStatus, ProvenanceTier


# ---------------------------------------------------------------- 上下文
@dataclass
class PipelineContext:
    """贯穿 9 环节的富化上下文（每阶段追加字段，不销毁）。"""
    case_id: str
    symptoms_text: str = ""
    structured: dict[str, Any] = field(default_factory=dict)   # 各阶段抽取的结构化信号
    meridian: dict[str, Any] = field(default_factory=dict)     # 辨证结论（何脏何经何虚实寒热）
    pattern: dict[str, Any] = field(default_factory=dict)      # 证候/主干分流
    candidates: list[str] = field(default_factory=list)        # 候选主穴（LLM 生成）
    layers: dict[str, Any] = field(default_factory=dict)      # 四层组装
    single_op: dict[str, Any] = field(default_factory=dict)   # 单操作信号自检
    rfu: dict[str, Any] = field(default_factory=dict)         # R-FU 机制级（上游主穴通道）
    safety: dict[str, Any] = field(default_factory=dict)      # 第一道安全门
    audit: list[str] = field(default_factory=list)            # 确定性校验发现


class Stage(Protocol):
    name: str
    def run(self, ctx: PipelineContext, sem: "SemanticAdapter") -> None: ...


# ---------------------------------------------------------------- LLM 语义适配器
class SemanticAdapter(Protocol):
    """LLM 语义环节接口。生产注入真实客户端，测试注入 Stub。"""
    def extract_observations(self, ctx: PipelineContext) -> dict[str, Any]: ...
    def decide_pattern(self, ctx: PipelineContext) -> dict[str, Any]: ...
    def pick_meridian(self, ctx: PipelineContext) -> dict[str, Any]: ...
    def propose_candidates(self, ctx: PipelineContext) -> list[str]: ...


class StubAdapter:
    """确定性测试桩：返回固定结构，供全链路单测。"""
    def __init__(self, obs=None, pattern=None, meridian=None, candidates=None):
        self.obs = obs or {}
        self.pattern = pattern or {}
        self.meridian = meridian or {}
        self.candidates = candidates or []
    def extract_observations(self, ctx): return dict(self.obs)
    def decide_pattern(self, ctx): return dict(self.pattern)
    def pick_meridian(self, ctx): return dict(self.meridian)
    def propose_candidates(self, ctx): return list(self.candidates)


# ---------------------------------------------------------------- 确定性校验函数
MAX_POINTS = 8
MIN_LAYERS_WITH_POINTS = 3
SINGLE_OP_RANGE = (1, 3)
# C1：灸法操作奇穴（不入针刺主穴集合）
CAI_OPERATIONAL_POINTS = {"肘尖", "天应", "天應"}


def check_max_points(ctx: PipelineContext) -> None:
    """8 穴上限（确定性纪律）。超上限报违规，不静默。"""
    n = len(set(ctx.candidates))
    if n > MAX_POINTS:
        ctx.audit.append("POINT-OVERFLOW: 候选 %d 穴 > 上限 %d" % (n, MAX_POINTS))


def check_four_layers(ctx: PipelineContext, single_op_active: bool) -> None:
    """四层模板：至少 3 层有穴（单操作例外：1–3 穴，不套四层）。"""
    if single_op_active:
        lo, hi = SINGLE_OP_RANGE
        n = len(set(ctx.candidates))
        if not (lo <= n <= hi):
            ctx.audit.append("SINGLE-OP-RANGE: 单操作应 %d–%d 穴，实际 %d" % (lo, hi, n))
        return
    filled = [k for k, v in ctx.layers.items() if v]
    if len(filled) < MIN_LAYERS_WITH_POINTS:
        ctx.audit.append("LAYER-MIN: 四层应至少 %d 层有穴，实际 %d" % (MIN_LAYERS_WITH_POINTS, len(filled)))


def check_c1_no_cai_in_points(ctx: PipelineContext) -> None:
    """C1：灸法操作奇穴不得入针刺主穴集合。"""
    bad = CAI_OPERATIONAL_POINTS & set(ctx.candidates)
    if bad:
        ctx.audit.append("C1-CAI-IN-POINTS: 灸法操作穴 %s 不应入针刺主穴，应降临床参考建议·手法注" % "、".join(sorted(bad)))


def check_rfu_gate(ctx: PipelineContext) -> bool:
    """R-FU 机制级闸门：仅当有『上一诊主穴』通道且原文含延续标记才触发。返回是否触发。"""
    has_channel = bool(ctx.rfu.get("prev_points"))
    has_marker = bool(ctx.rfu.get("continuation_marker"))
    if has_channel and has_marker:
        # 机制级：主穴 := 上一诊主穴（不再按四层重组）
        ctx.candidates = list(ctx.rfu.get("prev_points") or [])
        ctx.audit.append("RFU-TRIGGERED: 复用上一诊主穴（机制级）")
        return True
    ctx.audit.append("RFU-NOT-TRIGGERED: 无上游主穴通道或无延续标记，按四层重组" )
    return False


def check_safety_gate(ctx: PipelineContext) -> None:
    """第一道安全门（确定性）：气血大虚/房事后/大汗/酒后/体力不足→当下不下针。"""
    flags = {k: bool(ctx.safety.get(k)) for k in
             ("气血大虚", "房事后", "大汗后", "酒后", "体力不够")}
    if any(flags.values()):
        ctx.audit.append("SAFETY-HOLD: 命中 %s → 当下不下针（第一道安全门）" % "、".join(k for k, v in flags.items() if v))


# ---------------------------------------------------------------- 九个阶段
class InformationCheckStage:
    """环节 1 前置：信息完整性/缺失评估（确定性）。"""
    name = "1_information_check"
    def run(self, ctx, sem):
        missing = [k for k in ("主诉", "病程", "寒热", "二便", "睡眠") if not ctx.structured.get(k)]
        ctx.structured["missing"] = missing
        if missing:
            ctx.audit.append("INFO-MISSING: %s（如实标注，不臆造）" % "、".join(missing))


class SymptomExtractionStage:
    """环节 2+3（望/闻/切）：LLM 语义抽取 → 结构化字段（确定性消费）。"""
    name = "2_3_symptom_observation"
    def run(self, ctx, sem):
        ctx.structured.update(sem.extract_observations(ctx))


class PatternAssessmentStage:
    """环节 4 辨证定案：LLM 出脏/经/虚实/寒热，确定性校验枚举合法。"""
    name = "4_pattern_decide"
    VALID_QUIET = {"实", "虚", "实中带虚", "虚中带实", "纯虚", "unknown"}
    def run(self, ctx, sem):
        m = sem.decide_pattern(ctx)
        if m.get("虚实") and m["虚实"] not in self.VALID_QUIET:
            ctx.audit.append("PATTERN-BAD-ENUM: 虚实='%s' 非受控枚举" % m["虚实"])
        ctx.meridian.update(m)


class TrunkSplitStage:
    """环节 5 双主干分流（确定性关键词规则，可单测）。"""
    name = "5_trunk_split"
    TRUNK2_KEYWORDS = ("胆结石", "肾结石", "鸡眼", "疣", "面瘫", "足跟痛", "喉痛", "喘", "黄疸", "乳癌")
    def run(self, ctx, sem):
        hit = [k for k in self.TRUNK2_KEYWORDS if k in ctx.symptoms_text]
        trunk = "trunk2" if hit else "trunk1"
        ctx.pattern["trunk"] = trunk
        ctx.pattern["trunk2_hits"] = hit
        ctx.audit.append("TRUNK-%s: %s" % ("2" if trunk == "trunk2" else "1", "、".join(hit) if hit else "未命中特效词"))


class MeridianStage:
    """环节 6 选经：LLM 语义归经。"""
    name = "6_meridian"
    def run(self, ctx, sem):
        ctx.meridian.update(sem.pick_meridian(ctx))


class CandidatePointsStage:
    """环节 7 候选穴生成：LLM 生成 + 5.5 特效反查（确定性）+ 单操作自检。"""
    name = "7_candidates"
    def run(self, ctx, sem):
        # 5.5 特效反查（确定性关键词 → 特效库命中）
        hits = [k for k in TrunkSplitStage.TRUNK2_KEYWORDS if k in ctx.symptoms_text]
        ctx.pattern["reflex_hits"] = hits
        # LLM 生成候选
        ctx.candidates = list(sem.propose_candidates(ctx))
        # 单操作信号自检（确定性：命中放血/埋针/灸/米粒灸/支正）
        single = self._single_op(ctx)
        ctx.single_op["active"] = single
        ctx.audit.append("SINGLE-OP: %s" % ("命中" if single else "无，走四层"))

    @staticmethod
    def _single_op(ctx) -> bool:
        markers = ("放血", "埋耳针", "埋针", "米粒灸", "支正", "隔姜灸", "隔蒜灸")
        return any(m in ctx.symptoms_text for m in markers)


class ConsistencyStage:
    """环节 8 一致性/安全 + 四层组装（确定性纪律校验集中在此）。"""
    name = "8_consistency"
    def run(self, ctx, sem):
        check_rfu_gate(ctx)
        single = bool(ctx.single_op.get("active"))
        if not single:
            ctx.layers.setdefault("对症", [c for c in ctx.candidates])
            ctx.layers.setdefault("俞募背俞", [])
            ctx.layers.setdefault("八脉交会", [])
            ctx.layers.setdefault("特效奇穴", [c for c in ctx.candidates if c in CAI_OPERATIONAL_POINTS])
        check_max_points(ctx)
        check_four_layers(ctx, single_op_active=single)
        check_c1_no_cai_in_points(ctx)
        check_safety_gate(ctx)


def build_result(ctx: PipelineContext, run_id: str = "local",
                 model: str = "stub", skill_version: str = "v20.2") -> ReasoningResult:
    """组装 ReasoningResult（确定性）。"""
    clean = [c for c in ctx.candidates if c not in CAI_OPERATIONAL_POINTS]
    has_violation = any(a.startswith(("POINT-OVERFLOW", "LAYER-MIN", "C1-CAI", "SAFETY-HOLD"))
                        for a in ctx.audit)
    return ReasoningResult(
        result_id="rr_%s_%s" % (run_id, ctx.case_id),
        case_id=ctx.case_id,
        run_id=run_id,
        model=model,
        skill_version=skill_version,
        points=clean,
        layers=ctx.layers,
        reasoning_text=" | ".join(ctx.audit),
        provenance_tier=ProvenanceTier.LLM_DERIVED,
        status=RecordStatus.QUARANTINED if has_violation else RecordStatus.VALID,
    )


def run_pipeline(case_id: str, symptoms_text: str, sem: SemanticAdapter,
                 rfu: dict[str, Any] | None = None, safety: dict[str, Any] | None = None,
                 run_id: str = "local", model: str = "stub",
                 skill_version: str = "v20.2") -> ReasoningResult:
    """九环节 orchestrator（确定性顺序推进，语义经 sem 注入）。"""
    ctx = PipelineContext(case_id=case_id, symptoms_text=symptoms_text,
                          rfu=dict(rfu or {}), safety=dict(safety or {}))
    for stage in (InformationCheckStage(), SymptomExtractionStage(), PatternAssessmentStage(),
                  TrunkSplitStage(), MeridianStage(), CandidatePointsStage(),
                  ConsistencyStage()):
        stage.run(ctx, sem)
    return build_result(ctx, run_id=run_id, model=model, skill_version=skill_version)


__all__ = ["PipelineContext", "Stage", "SemanticAdapter", "StubAdapter", "run_pipeline",
           "build_result", "check_max_points", "check_four_layers", "check_c1_no_cai_in_points",
           "check_rfu_gate", "check_safety_gate"]
