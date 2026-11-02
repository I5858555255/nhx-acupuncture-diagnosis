"""知识条目与证据导入/归一/校验（仅依赖 domain）。"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
from typing import Any

from . import domain


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def knowledge_id_from_locator(path: str, locator: str | None) -> str:
    """稳定 KnowledgeItem ID：显式锚（行号）→ ki_<锚>；否则 ki_<sha1(path+locator)前12>。"""
    m = re.search(r"L(\d+)", locator or "")
    if m:
        return "ki_L%s" % m.group(1)
    return "ki_" + domain.BaseEntity().stable_id(path, locator or "")[:12]


def import_skill_markdown(path: str, tier: domain.ProvenanceTier | str = domain.ProvenanceTier.SKILL_TEXT,
                          max_line: int | None = None) -> list[domain.KnowledgeItem]:
    """把技能/教程 Markdown 切成 KnowledgeItem（按行锚定，保留原文，不写回源）。

    归一化：跳过空行/纯分隔线；每非空行 = 1 条 KnowledgeItem（locator = L<行号>）。
    tier 接受 ProvenanceTier 或 其字符串值。
    """
    if isinstance(tier, str):
        tier = domain.ProvenanceTier(tier)
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    items = []
    for i, line in enumerate(lines[:max_line] if max_line else lines, start=1):
        s = line.strip()
        if not s or set(s) <= {"-", "*", "#", " ", "="}:
            continue
        point_names = re.findall(r"[\u4e00-\u9fff]{2,4}", s)
        items.append(domain.KnowledgeItem(
            knowledge_id=knowledge_id_from_locator(path, "L%d" % i),
            body=s,
            source_path=path,
            source_locator="L%d" % i,
            body_sha256=sha256_text(s),
            point_names=point_names,
            provenance_tier=tier,
            status=domain.RecordStatus.VALID,
        ))
    return items


def evidence_id_for(refers_to: str, source_path: str, locator: str | None,
                    quote_sha256: str | None) -> str:
    return "ev_" + domain.BaseEntity().stable_id(refers_to, source_path,
                                                 locator or "", quote_sha256 or "")[:12]


def import_json_records(path: str, tier: domain.ProvenanceTier = domain.ProvenanceTier.HUMAN_LABELED,
                        id_field: str = "knowledge_id") -> tuple[list[domain.KnowledgeItem], list[dict[str, Any]]]:
    """导入 JSON 记录（如症状/结构化资产）。返回 (items, 被隔离记录)。"""
    raw = json.load(io.open(path, encoding="utf-8"))
    items, quar = [], []
    records = raw if isinstance(raw, list) else [raw]
    for r in records:
        try:
            item = domain.KnowledgeItem(
                knowledge_id=str(r.get(id_field) or knowledge_id_from_locator(path, None)),
                title=r.get("title"),
                body=r.get("body"),
                source_path=path,
                source_locator=r.get("source_locator"),
                provenance_tier=tier,
            )
            items.append(item)
        except Exception as e:  # 校验失败 → 隔离，不静默丢失
            quar.append({"path": path, "record": r, "reason": "%s: %s" % (type(e).__name__, e)})
    return items, quar


__all__ = ["knowledge_id_from_locator", "import_skill_markdown",
           "import_json_records", "evidence_id_for", "sha256_text"]
