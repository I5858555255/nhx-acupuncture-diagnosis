#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""nhx.domain — 五类核心实体（Case / KnowledgeItem / Evidence / ReasoningResult / RunManifest）。

Milestone 01 基础域模型。设计原则（ADR-001）：
- 类型化实体 + 不变量，零外部依赖（本包不 import 任何 LLM/提供方 SDK）；
- 每类带：schema_version / 稳定 ID / provenance_tier / 不确定性表达（status + confidence）；
- 用 Pydantic v2，导出 Draft 2020-12 JSON Schema；
- 中文路径/文本全程 UTF-8，字段允许 None + 显式 "unknown" 枚举表达不确定。
"""
from __future__ import annotations

import enum
import hashlib
from typing import Any, Literal, Optional

from pydantic import (
    BaseModel, ConfigDict, Field, field_validator, model_validator,
)

SCHEMA_VERSION = "1.0"


class ProvenanceTier(str, enum.Enum):
    """来源层级（不得混淆；LLM 派生内容必须显式标注，不得伪装成原书原文）。"""
    PRIMARY_TEXT = "primary_text"          # 原书原文
    SKILL_TEXT = "skill_text"            # 技能条文（教程提炼）
    LLM_DERIVED = "llm_derived"          # LLM 派生（盲法/推理输出）
    HUMAN_LABELED = "human_labeled"      # 人工标注
    EXTERNAL_API = "external_api"        # 外部 API（如 DeepSeek 输出）


class RecordStatus(str, enum.Enum):
    """记录状态（不确定性/生命周期）。"""
    VALID = "valid"
    QUARANTINED = "quarantined"          # 校验失败被隔离
    PROVISIONAL = "provisional"          # 待补全
    UNKNOWN = "unknown"


class BaseEntity(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=False)
    schema_version: str = SCHEMA_VERSION
    provenance_tier: ProvenanceTier = ProvenanceTier.HUMAN_LABELED
    status: RecordStatus = RecordStatus.VALID
    confidence: Optional[float] = Field(None, ge=0.0, le=1.0, description="0–1，None=未评估")

    def stable_id(self, *parts: str) -> str:
        """确定性稳定 ID：sha1 前 16 位。传入 (前缀, 各锚定字段)。"""
        h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]
        return h


# ---------------------------------------------------------------- Case
class Case(BaseEntity):
    """病例（脱敏症状串，非个人标识）。"""
    case_id: str
    source_path: Optional[str] = None
    source_locator: Optional[str] = None      # 行号/章节/页码
    symptoms_text: Optional[str] = None       # 原文症状串（保留原样）
    visit_type: Literal["首诊", "复诊", "unknown"] = "unknown"
    chain_group: Optional[str] = None          # R-FU 患者分组（复诊链）
    prev_case_id: Optional[str] = None
    symptoms: Optional[dict[str, Any]] = None  # 结构化字段（可空）
    created_utc: Optional[str] = None

    @property
    def id(self) -> str:
        return self.case_id

    @model_validator(mode="after")
    def _validate_id(self):
        if not self.case_id:
            raise ValueError("Case.case_id 必填（稳定 ID）")
        return self


# ---------------------------------------------------------------- KnowledgeItem
class KnowledgeItem(BaseEntity):
    """知识条目（原书条目 / 技能条文，来源层级明确）。"""
    knowledge_id: str                          # 稳定：ki_<锚> 或 sk_<节>
    title: Optional[str] = None
    body: Optional[str] = None                 # 原文/条文（保留原样）
    source_path: Optional[str] = None
    source_locator: Optional[str] = None       # 行号锚（如 L1925）
    body_sha256: Optional[str] = None          # 原文哈希（完整性）
    point_names: list[str] = Field(default_factory=list)  # 提及穴位（归一化前）

    @property
    def id(self) -> str:
        return self.knowledge_id


# ---------------------------------------------------------------- Evidence
class Evidence(BaseEntity):
    """证据引用（某结论引用了哪个知识条目/条文，带定位）。"""
    evidence_id: str                           # 稳定：ev_<sha1 前 12>
    refers_to: str                             # 被引用的 knowledge_id 或来源锚
    quote: Optional[str] = None               # 引用原文片段
    source_path: Optional[str] = None
    source_locator: Optional[str] = None
    source_sha256: Optional[str] = None

    @property
    def id(self) -> str:
        return self.evidence_id


# ---------------------------------------------------------------- ReasoningResult
class ReasoningResult(BaseEntity):
    """推理输出（某模型/某次 run 对某 case 的结构化结果）。"""
    result_id: str                             # 稳定：rr_<run_id>_<case_id>
    case_id: str
    run_id: Optional[str] = None
    model: Optional[str] = None
    skill_version: Optional[str] = None
    points: list[str] = Field(default_factory=list)       # 主穴（归一化前）
    layers: dict[str, Any] = Field(default_factory=dict)  # 主穴分层
    reasoning_text: Optional[str] = None
    gate_check: Optional[str] = None           # 闸门自检登记（若适用）

    @property
    def id(self) -> str:
        return self.result_id


# ---------------------------------------------------------------- RunManifest
class RunManifest(BaseEntity):
    """一次 run 的不可变清单（模型/技能版本/参数/哈希，供复现与审计）。"""
    run_id: str
    skill_version: Optional[str] = None
    model: Optional[str] = None
    params: dict[str, Any] = Field(default_factory=dict)
    case_ids: list[str] = Field(default_factory=list)
    source_manifest_sha256: Optional[str] = None   # 导入源资产清单的哈希
    skill_manifest_sha256: Optional[str] = None    # 技能副本清单的哈希
    input_hash: Optional[str] = None
    output_hash: Optional[str] = None
    timestamp_utc: Optional[str] = None
    notes: Optional[str] = None

    @property
    def id(self) -> str:
        return self.run_id


ENTITIES = (Case, KnowledgeItem, Evidence, ReasoningResult, RunManifest)


def export_schemas(dest_dir: str) -> list[str]:
    """把五类实体导出为 Draft 2020-12 JSON Schema 文件，返回路径列表。"""
    import json
    import os
    os.makedirs(dest_dir, exist_ok=True)
    paths = []
    for cls in ENTITIES:
        path = os.path.join(dest_dir, "%s.schema.json" % cls.__name__)
        schema = cls.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = "https://nhx.local/schemas/%s" % cls.__name__
        schema["title"] = cls.__name__
        schema["x_nhx"] = {"schema_version": SCHEMA_VERSION,
                           "stable_id_field": {"Case": "case_id",
                                               "KnowledgeItem": "knowledge_id",
                                               "Evidence": "evidence_id",
                                               "ReasoningResult": "result_id",
                                               "RunManifest": "run_id"}[cls.__name__]}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(schema, f, ensure_ascii=False, indent=2)
        paths.append(path)
    return paths


__all__ = [
    "ProvenanceTier", "RecordStatus", "BaseEntity",
    "Case", "KnowledgeItem", "Evidence", "ReasoningResult", "RunManifest",
    "ENTITIES", "export_schemas", "SCHEMA_VERSION",
]
