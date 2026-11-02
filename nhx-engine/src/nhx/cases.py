"""病例与金标准导入（只读；pkl 结构显式版本化，不假定内部字段）。"""
from __future__ import annotations

import json
import os
import pickle
from typing import Any

from . import domain, knowledge


def import_case_json(path: str, tier: domain.ProvenanceTier = domain.ProvenanceTier.HUMAN_LABELED) -> domain.Case:
    """导入单案 JSON（*_symptoms_v2.json 或盲法 runs/*.json 症状体）。"""
    d = json.load(open(path, encoding="utf-8"))
    case = domain.Case(
        case_id=str(d.get("case_id") or os.path.basename(path).split("_")[0]),
        source_path=path,
        symptoms_text=d.get("symptoms_text"),
        visit_type=d.get("visit_type") or "unknown",
        chain_group=d.get("chain_group"),
        prev_case_id=d.get("prev_case_id"),
        symptoms={k: v for k, v in d.items()
                  if k not in ("case_id", "doc", "block")},
        provenance_tier=tier,
    )
    return case


def import_gold_pkl(path: str) -> tuple[list[str], dict[str, list[str]]]:
    """导入金标准 pickle。显式假设的 schema（版本化、可校验）：
        obj["case_ids"]    : list[str]
        obj["results"][case_id]["gold_members"] : list[str]
    返回 (case_ids, {case_id: 归一化后的 gold 集合列表})。结构不符则抛错（不静默）。
    """
    with open(path, "rb") as f:
        obj = pickle.load(f)
    if "case_ids" not in obj or "results" not in obj:
        raise ValueError("gold pkl schema 不符：缺 'case_ids' 或 'results'（%s）" % path)
    case_ids = list(obj["case_ids"])
    gold: dict[str, list[str]] = {}
    for c in case_ids:
        res = obj["results"].get(c, {})
        members = res.get("gold_members")
        if members is None:
            raise ValueError("gold pkl 记录缺 'gold_members'：%s" % c)
        gold[c] = list(members)
    return case_ids, gold


def import_run_manifest_outputs(path: str) -> tuple[list[domain.ReasoningResult], dict[str, Any]]:
    """导入一次 run 的 runs/ 目录，生成 ReasoningResult + 统计（dry 只读）。"""
    results: list[domain.ReasoningResult] = []
    stats: dict[str, Any] = {"total": 0, "ok": 0, "skipped": 0, "models": set()}
    for fname in sorted(os.listdir(path)):
        if not fname.endswith(".json"):
            continue
        p = os.path.join(path, fname)
        d = json.load(open(p, encoding="utf-8"))
        stats["total"] += 1
        status = str(d.get("status", "OK")).upper()
        if status == "OK" and d.get("主穴"):
            stats["ok"] += 1
        else:
            stats["skipped"] += 1
        model = d.get("model")
        if model:
            stats["models"].add(model)
        results.append(domain.ReasoningResult(
            result_id="rr_%s" % d.get("case_id", fname[:-5]),
            case_id=str(d.get("case_id", fname[:-5])),
            model=model,
            skill_version=d.get("skill_version"),
            points=list(d.get("主穴") or []),
            layers=d.get("主穴分层") or {},
            reasoning_text=d.get("推理要点"),
            gate_check=d.get("闸门自检"),
            provenance_tier=domain.ProvenanceTier.LLM_DERIVED
            if model not in (None,) else domain.ProvenanceTier.HUMAN_LABELED,
            status=domain.RecordStatus.VALID if status == "OK" and d.get("主穴")
            else domain.RecordStatus.QUARANTINED,
        ))
    stats["models"] = sorted(stats["models"])  # 可序列化
    return results, stats


__all__ = ["import_case_json", "import_gold_pkl", "import_run_manifest_outputs"]
