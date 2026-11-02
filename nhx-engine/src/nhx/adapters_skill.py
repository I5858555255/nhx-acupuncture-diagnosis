"""Skill adapter — 把"读技能文件 + 跑九环节 pipeline + 产出 ReasoningResult"封装。

设计（Stage 5）：
- 接受 LLM 客户端（SemanticAdapter）注入，不绑定任何提供方 SDK；
- 读技能 Markdown（只读，复用 knowledge.import_skill_markdown）→ 把环节语义交给 LLM adapter；
- 确定性纪律（穴量/互斥/C1/R-FU/安全门）由 reasoning.pipeline 校验，不在此重复实现；
- 可被 Stage 7 工作台与生产 CLI 复用。
"""
from __future__ import annotations

import os
from typing import Any

from . import knowledge, reasoning


class SkillAdapter:
    """技能适配器：技能文件路径 + LLM 语义适配器 → 九环节推理。"""

    def __init__(self, skill_md_path: str, semantic: reasoning.SemanticAdapter,
                 skill_version: str = "v20.2"):
        self.skill_md_path = skill_md_path
        self.semantic = semantic
        self.skill_version = skill_version
        # 预读技能条文（只读；作为 LLM 提示上下文，不写回源）
        self._skill_items = knowledge.import_skill_markdown(skill_md_path, tier="skill_text")

    def diagnose(self, case_id: str, symptoms_text: str,
                 rfu: dict[str, Any] | None = None,
                 safety: dict[str, Any] | None = None,
                 run_id: str = "local") -> reasoning.ReasoningResult:
        """跑九环节（确定性 orchestrator + 注入的 LLM 语义）。"""
        return reasoning.run_pipeline(
            case_id=case_id,
            symptoms_text=symptoms_text,
            sem=self.semantic,
            rfu=rfu,
            safety=safety,
            run_id=run_id,
            model="skill-adapter",
            skill_version=self.skill_version,
        )

    @property
    def skill_line_count(self) -> int:
        return len(self._skill_items)


__all__ = ["SkillAdapter"]
