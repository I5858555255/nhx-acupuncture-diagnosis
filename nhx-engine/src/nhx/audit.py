"""完整性审计（重复 ID / 断链引用 / 枚举漂移 / 源哈希漂移）+ JSON/Markdown 报告。"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any

from . import domain, knowledge

SEV = {"error": 0, "warning": 1, "info": 2}


class Finding:
    def __init__(self, code: str, severity: str, location: str, message: str,
                 record_id: str | None = None, remediation: str = ""):
        self.code = code
        self.severity = severity
        self.location = location
        self.message = message
        self.record_id = record_id
        self.remediation = remediation

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "severity": self.severity, "location": self.location,
                "record_id": self.record_id, "message": self.message,
                "remediation": self.remediation}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def audit_duplicate_ids(items: list[domain.KnowledgeItem]) -> list[Finding]:
    seen: dict[str, int] = {}
    out = []
    for it in items:
        seen[it.knowledge_id] = seen.get(it.knowledge_id, 0) + 1
    for kid, n in seen.items():
        if n > 1:
            out.append(Finding("DUP-ID", "error", "-", "重复 KnowledgeItem ID ×%d" % n,
                               record_id=kid, remediation="按 ADR-001 稳定 ID 策略去重（同锚同行号应合并）"))
    return out


def audit_broken_evidence(evid: list[domain.Evidence],
                          known_kids: set[str]) -> list[Finding]:
    out = []
    for e in evid:
        target = e.refers_to
        m = re.match(r"ki_L(\d+)", target)
        resolved = (m.group(0) in known_kids) if m else (target in known_kids)
        if not resolved:
            out.append(Finding("BROKEN-REF", "error", e.source_path or "-",
                               "Evidence 引用的 KnowledgeItem 不存在",
                               record_id=e.evidence_id,
                               remediation="补建被引用的 KnowledgeItem 或修正 refers_to"))
    return out


def audit_enum_status(items: list[domain.KnowledgeItem]) -> list[Finding]:
    out = []
    valid_tiers = {t.value for t in domain.ProvenanceTier}
    valid_status = {s.value for s in domain.RecordStatus}
    for it in items:
        if it.provenance_tier.value not in valid_tiers:
            out.append(Finding("BAD-ENUM-TIER", "error", it.source_path or "-",
                               "provenance_tier 非法枚举", record_id=it.knowledge_id))
        if it.status.value not in valid_status:
            out.append(Finding("BAD-ENUM-STATUS", "error", it.source_path or "-",
                               "status 非法枚举", record_id=it.knowledge_id))
    return out


def audit_source_hash_drift(assets: list[dict[str, Any]],
                            baseline: dict[str, str]) -> list[Finding]:
    """assets：当前文件清单 [{path, sha256}]；baseline：路径→sha256 基线。"""
    out = []
    for a in assets:
        p, now = a["path"], a["sha256"]
        base = baseline.get(p)
        if base is None:
            out.append(Finding("SRC-ADDED", "info", p, "基线中不存在的源文件（新增）"))
        elif base != now:
            out.append(Finding("SRC-DRIFT", "error", p,
                               "源文件 SHA-256 漂移（导入不应改写源）",
                               remediation="从只读基线恢复该源文件；检查导入器是否误写源路径"))
    return out


def build_report(findings: list[Finding], out_json: str, out_md: str) -> dict[str, Any]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    report = {"counts": counts, "findings": [f.as_dict() for f in
                                              sorted(findings, key=lambda x: (SEV[x.severity], x.code))]}
    json.dump(report, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    lines = ["# Integrity Audit Report", ""]
    lines.append("| severity | count |")
    lines.append("|---|---|")
    for k in ("error", "warning", "info"):
        lines.append("| %s | %d |" % (k, counts.get(k, 0)))
    lines.append("")
    lines.append("## findings")
    for f in report["findings"]:
        lines.append("- **[%s]** `%s` %s — %s%s" % (
            f["severity"], f["code"], f["record_id"] or "-", f["message"],
            ("\n  修复：%s" % f["remediation"]) if f.get("remediation") else ""))
    open(out_md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return report


__all__ = ["Finding", "sha256_file", "audit_duplicate_ids", "audit_broken_evidence",
           "audit_enum_status", "audit_source_hash_drift", "build_report"]
