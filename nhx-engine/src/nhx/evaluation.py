"""评估协议隔离层 — 委托 canonical_scorer 唯一口径 + 不可变 run manifest。

Stage 6 原则（docs/stage6_plan_and_risks.md）：
- 只比对 runs/（LLM 派生输出）与 gold（人工标注）；不读源病例、不调参、不追分；
- F1 / 归一化一律委托 benchmark_v2/canonical_scorer（normalize_units + per_case_metrics），
  不另造口径；canonical_scorer 不可用则显式抛错；
- 每次评估产 RunManifest（一次性写 + SHA-256 侧车），供复现与审计；
- 误差分类 FP/FN/exact 供 Stage 7 工作台对比。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any

from .domain import RunManifest, RecordStatus, ProvenanceTier


# ---------------------------------------------------------------- canonical_scorer 委托
_scoring_cache: dict[str, Any] = {}


def _load_canonical_scorer(repo_root: str | None = None) -> Any:
    """定位并加载 benchmark_v2/canonical_scorer（唯一评分口径真源）。不可用则抛错。"""
    if "scorer" in _scoring_cache:
        return _scoring_cache["scorer"]
    root = _find_repo_root(repo_root)
    bench_dir = os.path.join(root, "盲法对照实验", "benchmark_v2")
    scorer_path = os.path.join(bench_dir, "canonical_scorer.py")
    if not os.path.isfile(scorer_path):
        raise FileNotFoundError(
            "canonical_scorer.py 不可用（%s）——评估层不另造口径，请定位 benchmark_v2。" % scorer_path)
    import importlib.util
    spec = importlib.util.spec_from_file_location("nhx_canonical_scorer", scorer_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _scoring_cache["scorer"] = mod
    return mod


def _find_repo_root(start: str | None = None) -> str:
    """上溯定位仓库根（含 doubao-acupuncture-diagnosis）。"""
    d = start or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for _ in range(8):
        if os.path.isdir(os.path.join(d, "doubao-acupuncture-diagnosis")):
            return d
        d = os.path.dirname(d)
    raise FileNotFoundError("无法定位仓库根（缺 doubao-acupuncture-diagnosis/）")


# ---------------------------------------------------------------- 评估
def _record_pred(d: dict) -> list[str]:
    """从一条 run 记录取"主穴"预测（兼容 主穴 / points 两种键）。"""
    return d.get("主穴") or d.get("points") or []


def _record_layers(d: dict) -> dict:
    return d.get("主穴分层") or d.get("layers") or {}


def score_run(runs_dir: str, gold: dict[str, set], repo_root: str | None = None) -> dict[str, Any]:
    """对 runs_dir 下每案与 gold 比对，委托 canonical_scorer 口径。

    gold: {case_id: set(规范穴)}。返回聚合 + 逐案明细 + 误差分类。
    """
    scorer = _load_canonical_scorer(repo_root)
    per: dict[str, Any] = {}
    missing_runs, missing_gold, f1s, jac_s = [], [], [], []
    fp_fns: dict[str, dict[str, list[str]]] = {}
    exact = 0
    for cid in sorted(gold):
        pfile = os.path.join(runs_dir, cid + ".json")
        if not os.path.isfile(pfile):
            missing_runs.append(cid)
            continue
        g = set(gold.get(cid, ()))
        if not g:
            missing_gold.append(cid)
            continue
        rec = json.load(io.open(pfile, encoding="utf-8"))
        pred = _record_pred(rec)
        m = scorer.per_case_metrics(g, set(scorer.normalize_units(pred)))
        per[cid] = {"f1": m["f1"], "jac": m["jac"], "tp": m["tp"], "fp": m["fp"], "fn": m["fn"],
                    "layers": _record_layers(rec),
                    "model": rec.get("model"), "status": str(rec.get("status", "OK")).upper()}
        fp_fns[cid] = {"fp": [], "fn": []}
        f1s.append(m["f1"] or 0.0)
        jac_s.append(m["jac"] or 0.0)
        if m["fp"] == 0 and m["fn"] == 0 and m["tp"] > 0:
            exact += 1
    n = len(per)
    agg = {
        "cases_scored": n,
        "missing_runs": missing_runs,
        "missing_gold": missing_gold,
        "f1_mean": (sum(f1s) / n) if n else None,
        "jac_mean": (sum(jac_s) / n) if n else None,
        "exact_hits": exact,
        "exact_rate": (exact / n) if n else None,
    }
    return {"aggregate": agg, "per_case": per, "errors": fp_fns,
            "scorer": "canonical_scorer (normalize_units + per_case_metrics)"}


def classify_error(cid: str, m: dict) -> str:
    """误差分类：exact / over-prediction(多) / under-prediction(漏) / mixed。"""
    fp, fn = m.get("fp", 0), m.get("fn", 0)
    if fp == 0 and fn == 0 and m.get("tp", 0) > 0:
        return "exact"
    if fp > 0 and fn == 0:
        return "over"
    if fn > 0 and fp == 0:
        return "under"
    return "mixed"


# ---------------------------------------------------------------- 不可变 manifest
def _manifest_hash(m: RunManifest) -> str:
    return hashlib.sha256(json.dumps(m.model_dump(), ensure_ascii=False,
                                     sort_keys=True).encode("utf-8")).hexdigest()


def write_manifest(run: RunManifest, out_json: str, allow_rewrite: bool = False) -> str:
    """一次性写 RunManifest + SHA-256 侧车；二次写同 run_id 哈希校验（防篡改）。

    返回 manifest 的 SHA-256。若目标已存在且哈希不同 → 抛错（不可变）；相同则幂等跳过。
    """
    side = out_json + ".sha256"
    new_hash = _manifest_hash(run)
    if os.path.isfile(out_json):
        old_hash = open(side, encoding="utf-8").read().strip() if os.path.isfile(side) else _manifest_hash(
            RunManifest(**json.load(io.open(out_json, encoding="utf-8"))))
        if old_hash != new_hash and not allow_rewrite:
            raise ValueError(
                "RunManifest 不可变：run_id=%s 已存在且哈希 %s ≠ 新 %s（须 --allow-rewrite 覆盖）"
                % (run.run_id, old_hash[:12], new_hash[:12]))
    os.makedirs(os.path.dirname(out_json) or ".", exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(run.model_dump(), f, ensure_ascii=False, indent=1)
    with open(side, "w", encoding="utf-8") as f:
        f.write(new_hash + "\n")
    return new_hash


def manifest_from_score(scored: dict, run_id: str, model: str, skill_version: str,
                        case_ids: list[str], source_manifest_sha: str | None = None) -> RunManifest:
    """从一次评分结果 + run 元数据组装 RunManifest。"""
    agg = scored["aggregate"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # 输出哈希＝逐案明细的确定性哈希（供复现比对）
    out_blob = json.dumps(scored["per_case"], ensure_ascii=False, sort_keys=True)
    return RunManifest(
        run_id=run_id,
        skill_version=skill_version,
        model=model,
        params={"f1_mean": agg["f1_mean"], "exact_rate": agg["exact_rate"],
                "cases_scored": agg["cases_scored"]},
        case_ids=sorted(case_ids),
        source_manifest_sha256=source_manifest_sha,
        output_hash=hashlib.sha256(out_blob.encode("utf-8")).hexdigest(),
        timestamp_utc=now,
        status=RecordStatus.VALID,
        provenance_tier=ProvenanceTier.HUMAN_LABELED,
    )


__all__ = ["score_run", "classify_error", "write_manifest", "manifest_from_score",
           "_load_canonical_scorer"]
