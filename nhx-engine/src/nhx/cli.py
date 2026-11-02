"""CLI 入口 — nhx inventory / import-legacy --dry-run / validate-schemas / audit-assets。

Milestone 01：以 CLI 为呈现层；默认 dry-run，写操作只进新输出目录。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import domain, knowledge, cases, audit

# 冻结源资产根（相对仓库根），导入前后 SHA-256 必须不变
FROZEN_ROOTS = [
    "doubao-acupuncture-diagnosis",
    "doubao-acupuncture-diagnosis_v10", "doubao-acupuncture-diagnosis_v11",
    "doubao-acupuncture-diagnosis_v12", "doubao-acupuncture-diagnosis_v13",
    "doubao-acupuncture-diagnosis_v13rc1", "doubao-acupuncture-diagnosis_v14r1",
    "doubao-acupuncture-diagnosis_v14r2", "doubao-acupuncture-diagnosis_v14r5",
    "doubao-acupuncture-diagnosis_v14r7",
    "_archive",
]


def _repo_root(cli_root: str | None) -> str:
    """nhx-engine 位于 <repo>/nhx-engine，故上溯一级。"""
    return cli_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cmd_inventory(root: str, out: str, dry_run: bool) -> int:
    """生成冻结资产 SHA-256 清单（只读；写 manifest 到 out，不动源）。"""
    manifest: dict[str, str] = {}
    order = []
    for r in FROZEN_ROOTS:
        base = os.path.join(root, r)
        if not os.path.isdir(base):
            continue
        for dp, dn, fn in os.walk(base):
            for f in sorted(fn):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, root).replace("\\", "/")
                manifest[rel] = audit.sha256_file(p)
                order.append(rel)
    order.sort()
    payload = {"root": os.path.abspath(root), "count": len(manifest), "files": manifest}
    if not dry_run:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
    print("inventory: %d frozen files (dry-run=%s)" % (len(manifest), dry_run))
    if dry_run:
        print("[dry-run] manifest 未写入；去掉 --dry-run 生成 %s" % out)
    return 0


def cmd_validate_schemas(root: str, dest: str) -> int:
    paths = domain.export_schemas(dest)
    print("exported %d Draft 2020-12 schemas to %s" % (len(paths), dest))
    for p in paths:
        s = json.load(open(p, encoding="utf-8"))
        assert s.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    print("all five schemas carry Draft 2020-12 marker")
    return 0


def cmd_import_legacy(root: str, out: str, dry_run: bool) -> int:
    """只读导入一个技能 Markdown 为 KnowledgeItem（幂等；源不改）。"""
    skill_md = os.path.join(root, "doubao-acupuncture-diagnosis", "SKILL.md")
    items = knowledge.import_skill_markdown(skill_md)
    dup = audit.audit_duplicate_ids(items)
    bad = audit.audit_enum_status(items)
    # 归一化输出（确定性排序）
    norm = [it.model_dump() for it in sorted(items, key=lambda x: x.knowledge_id)]
    if not dry_run:
        os.makedirs(os.path.join(out, "knowledge"), exist_ok=True)
        with open(os.path.join(out, "knowledge", "knowledge_items.json"), "w", encoding="utf-8") as f:
            json.dump(norm, f, ensure_ascii=False, indent=1)
    print("import-legacy: %d KnowledgeItem (dry-run=%s, dup=%d, badenum=%d)"
          % (len(items), dry_run, len(dup), len(bad)))
    return 0


def cmd_audit_assets(root: str, manifest: str, out_json: str, out_md: str, dry_run: bool) -> int:
    """读当前冻结资产 → 与 manifest 基线比对源哈希漂移。"""
    baseline = json.load(open(manifest, encoding="utf-8"))["files"]
    current = []
    for r in FROZEN_ROOTS:
        base = os.path.join(root, r)
        if not os.path.isdir(base):
            continue
        for dp, dn, fn in os.walk(base):
            for f in sorted(fn):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, root).replace("\\", "/")
                current.append({"path": rel, "sha256": audit.sha256_file(p)})
    findings = audit.audit_source_hash_drift(current, baseline)
    rep = audit.build_report(findings, out_json, out_md)
    print("audit-assets: errors=%d warnings=%d info=%d"
          % (rep["counts"]["error"], rep["counts"]["warning"], rep["counts"]["info"]))
    return 1 if rep["counts"]["error"] else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="nhx",
                                 description="NHX 针灸研究工程 CLI（Milestone 01 基础）")
    ap.add_argument("--root", default=None, help="仓库根（默认 nhx-engine 上级目录）")
    sub = ap.add_subparsers(dest="cmd")

    p_inv = sub.add_parser("inventory", help="生成冻结资产 SHA-256 清单")
    p_inv.add_argument("--out", default="data/manifests/legacy_assets.sha256")
    p_inv.add_argument("--dry-run", action="store_true", default=True)
    p_inv.add_argument("--commit", dest="dry_run", action="store_false",
                       help="实际写入 manifest（默认 dry-run）")

    p_sch = sub.add_parser("validate-schemas", help="导出并校验五类 Draft 2020-12 schema")
    p_sch.add_argument("--dest", default="data/schemas")

    p_imp = sub.add_parser("import-legacy", help="只读导入技能 Markdown → KnowledgeItem")
    p_imp.add_argument("--out", default="data/normalized")
    p_imp.add_argument("--dry-run", action="store_true", default=True)
    p_imp.add_argument("--commit", dest="dry_run", action="store_false")

    p_aud = sub.add_parser("audit-assets", help="比对源 SHA-256 漂移")
    p_aud.add_argument("--manifest", default="data/manifests/legacy_assets.sha256")
    p_aud.add_argument("--out-json", default="data/normalized/audit_report.json")
    p_aud.add_argument("--out-md", default="data/normalized/audit_report.md")

    a = ap.parse_args(argv)
    root = _repo_root(a.root)
    if a.cmd == "inventory":
        return cmd_inventory(root, a.out, a.dry_run)
    if a.cmd == "validate-schemas":
        return cmd_validate_schemas(root, a.dest)
    if a.cmd == "import-legacy":
        return cmd_import_legacy(root, a.out, a.dry_run)
    if a.cmd == "audit-assets":
        return cmd_audit_assets(root, a.manifest, a.out_json, a.out_md, getattr(a, "dry_run", True))
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
