"""CLI 入口 — nhx inventory / import-legacy --dry-run / validate-schemas / audit-assets。

Milestone 01：以 CLI 为呈现层；默认 dry-run，写操作只进新输出目录。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import domain, knowledge, cases, audit, evaluation, workbench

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

# 生成物 runs（gitignored，可重建，但与真源同审——防被导入器误写）
GENERATED_RUNS = [
    "_blind_bundle_out/blind_v20_2_baseline_bundle/runs",
    "_blind_bundle_out/blind_v20_2_baseline_bundle/runs_deepseek",
    "_blind_bundle_out/blind_v20_3_bundle/runs",
    "_blind_bundle_out/blind_v20_4_bundle/runs",
]


def _repo_root(cli_root: str | None) -> str:
    """nhx-engine 位于 <repo>/nhx-engine，故上溯一级。"""
    return cli_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cmd_inventory(root: str, out: str, dry_run: bool) -> int:
    """生成冻结资产 SHA-256 清单（只读；写 manifest 到 out，不动源）。"""
    manifest: dict[str, dict] = {}
    for r in FROZEN_ROOTS:
        base = os.path.join(root, r)
        if not os.path.isdir(base):
            continue
        for dp, dn, fn in os.walk(base):
            for f in sorted(fn):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, root).replace("\\", "/")
                manifest[rel] = {"sha256": audit.sha256_file(p), "class": "source"}
    for g in GENERATED_RUNS:
        base = os.path.join(root, g)
        if not os.path.isdir(base):
            continue
        for dp, dn, fn in os.walk(base):
            for f in sorted(fn):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, root).replace("\\", "/")
                manifest[rel] = {"sha256": audit.sha256_file(p), "class": "generated"}
    order = sorted(manifest)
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
    """读当前冻结资产（真源 + 生成物 runs）→ 与 manifest 基线比对源哈希漂移。"""
    raw_files = json.load(open(manifest, encoding="utf-8"))["files"]
    # 兼容两种基线格式：{path: sha} 或 {path: {sha256, class}}
    baseline = {}
    for p, v in raw_files.items():
        baseline[p] = v["sha256"] if isinstance(v, dict) else v
    current = []
    for r in FROZEN_ROOTS + GENERATED_RUNS:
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


def cmd_score_runs(root: str, runs_dir: str, gold_pkl: str, out_json: str,
                   out_md: str) -> int:
    """Stage 6：对一次 runs/ 与 gold 委托 canonical_scorer 算分 + 产 manifest。"""
    import pickle
    gobj = pickle.load(open(gold_pkl, "rb"))
    gold = {c: set(gobj["results"][c]["gold_members"]) for c in gobj["case_ids"]}
    res = evaluation.score_run(runs_dir, gold, repo_root=root)
    m = evaluation.manifest_from_score(res, run_id="cli-score", model="(delegated)",
                                      skill_version="(unknown)", case_ids=list(res["per_case"]))
    man_path = os.path.join(os.path.dirname(out_json), "run_manifest.json")
    h = evaluation.write_manifest(m, man_path, allow_rewrite=True)
    agg = res["aggregate"]
    print("score-runs: F1=%.4f exact=%.4f n=%d (scorer=%s)"
          % (agg["f1_mean"] or 0, agg["exact_rate"] or 0, agg["cases_scored"], res["scorer"]))
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("# score-runs\n\nF1=%.4f exact=%.4f n=%d\nmanifest_hash=%s\n"
                % (agg["f1_mean"] or 0, agg["exact_rate"] or 0, agg["cases_scored"], h))
    return 0


def cmd_workbench(root: str, runs_dirs: list[str], gold_pkl: str, cases: list[str],
                  out_html: str, labels: list[str] | None = None,
                  sort: str = "none", min_f1: float | None = None,
                  max_f1: float | None = None, evidence: bool = False,
                  strict: bool = False) -> int:
    """Stage 7：多档对比 + 证据回溯 + 自包含离线 HTML 报告。

    labels（可选）：与 runs_dirs 等长，自定义每档标签；缺省按"父目录/末段"尾段推断。
    sort：none|f1_asc|f1_desc（按首档 F1 排序 traces，f1_asc=最差在前）；
          min_f1/max_f1：按首档 F1 区间过滤 traces；evidence：用 SKILL.md 知识池回填证据链。
    """
    import pickle
    gobj = pickle.load(open(gold_pkl, "rb"))
    gold = {c: set(gobj["results"][c]["gold_members"]) for c in gobj["case_ids"]}
    labeled = {}
    for i, d in enumerate(runs_dirs):
        if labels and i < len(labels):
            label = labels[i]
        else:
            norm = d.replace("\\", "/")
            parts = [p for p in norm.split("/") if p]
            label = "/".join(parts[-2:]) if len(parts) >= 2 else parts[-1]
        key = label if label not in labeled else "%s_%d" % (label, i)
        labeled[key] = d
    cmp = workbench.compare_runs(labeled, {c: gold.get(c, set()) for c in cases if c in gold},
                                 repo_root=root)
    # 首档 F1 表（供排序/过滤）
    first_col = cmp["columns"][0] if cmp["columns"] else None
    per_case_f1 = cmp["rows"][first_col]["per_case"] if first_col else {}
    pool: list = []
    if evidence:
        skill_md = os.path.join(root, "doubao-acupuncture-diagnosis", "SKILL.md")
        if os.path.isfile(skill_md):
            pool = knowledge.import_skill_markdown(skill_md)
    # 整组命中逐案明细（回填 evidence 链；盲区案可见 C0 未命中）
    gh_result = evaluation.group_hit(runs_dirs[0], {c: gold.get(c, set()) for c in cases if c in gold},
                                     repo_root=root)
    gh_per = gh_result["per_case"]
    base_traces = [workbench.case_evidence_trace(c, runs_dirs[0], pool or None, strict=strict,
                                                  group_hit_detail=gh_per.get(c))
                    for c in cases
                    if os.path.isfile(os.path.join(runs_dirs[0], c + ".json"))]
    traces = workbench.filter_or_subset(base_traces, set(cases))
    if min_f1 is not None or max_f1 is not None:
        traces = workbench.filter_by_f1_range(traces, per_case_f1, min_f1, max_f1)
    if sort == "f1_asc":
        traces = workbench.sort_traces(traces, per_case_f1, "asc")
    elif sort == "f1_desc":
        traces = workbench.sort_traces(traces, per_case_f1, "desc")
    # 盲区案对照表（审计视图，嵌入 HTML；不补数据）
    from . import blind_cases
    blind_rep = blind_cases.blind_case_report(
        runs_dirs[0], pool or [], {c: gold.get(c, set()) for c in cases if c in gold},
        repo_root=root, strict=strict)
    workbench.render_html_report(cmp, traces, out_html, blind_rep=blind_rep)
    print("workbench: %d columns, %d case traces (sort=%s, f1 in [%s,%s], evidence=%s, "
          "blind=%d) -> %s"
          % (len(cmp["columns"]), len(traces), sort,
             "无下限" if min_f1 is None else min_f1,
             "无上限" if max_f1 is None else max_f1, evidence,
             blind_rep["blind_count"], out_html))
    return 0


def cmd_blind_cases(root: str, runs_dir: str, gold_pkl: str, out_md: str,
                    strict: bool = False) -> int:
    """盲区案对照表：拉出 runs 里 C0 主穴组 Jaccard=0（词表零命中）的案，逐案标缺失穴。

    纯离线、不补数据；委托 SKILL.md 知识池 + evaluation.group_hit（canonical 口径）。
    """
    import pickle
    from . import blind_cases
    gobj = pickle.load(open(gold_pkl, "rb"))
    gold = {c: set(gobj["results"][c]["gold_members"]) for c in gobj["case_ids"]}
    skill_md = os.path.join(root, "doubao-acupuncture-diagnosis", "SKILL.md")
    pool = knowledge.import_skill_markdown(skill_md) if os.path.isfile(skill_md) else []
    rep = blind_cases.blind_case_report(runs_dir, pool, gold, repo_root=root, strict=strict)
    blind_cases.render_blind_md(rep, out_md)
    print("blind-cases: %d 盲区案 / %d 总案（strict=%s）-> %s"
          % (rep["blind_count"], rep["total"], strict, out_md))
    return 0


def cmd_capability_profile(root: str, runs_list: list[str], gold_pkl: str,
                           out_html: str, top_n: int = 10, tau: float = 0.9,
                           labels: list[str] | None = None) -> int:
    """能力画像：单列（1 runs）或多列对比（--runs 多次 + --label），纯离线数字底稿。"""
    import pickle
    from . import capability_profile, knowledge
    gobj = pickle.load(open(gold_pkl, "rb"))
    gold = {c: set(gobj["results"][c]["gold_members"]) for c in gobj["case_ids"]}
    skill_md = os.path.join(root, "doubao-acupuncture-diagnosis", "SKILL.md")
    pool = knowledge.import_skill_markdown(skill_md) if os.path.isfile(skill_md) else []
    labels = labels or ["col%d" % (i + 1) for i in range(len(runs_list))]
    if len(labels) != len(runs_list):
        labels = (labels + ["col%d" % (i + 1) for i in range(len(runs_list))])[:len(runs_list)]
    profiles = []
    for rd in runs_list:
        prof = capability_profile.capability_profile(rd, gold, repo_root=root,
                                                     pool=pool, tau=tau, top_n=top_n)
        profiles.append(prof)
    if len(profiles) == 1:
        capability_profile.render_profile_html(profiles[0], out_html)
    else:
        capability_profile.render_profile_html_multi(profiles, labels, out_html)
    if profiles:
        p0 = profiles[0]
        print("capability-profile: %d 列 %s | F1=%s strict=%s/%s best-J=%s blind=%s/%d -> %s" % (
            len(profiles), "/".join(labels),
            p0["f1_mean"], p0["group_hit"].get("strict_hits", 0), p0["cases"],
            p0["group_hit"].get("best_jac_mean"),
            p0["blind_count"], p0["blind_total"], out_html))
    return 0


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

    p_sr = sub.add_parser("score-runs", help="Stage 6：委托 canonical_scorer 给一次 runs/ 算分")
    p_sr.add_argument("--runs", required=True, help="runs 目录（含 <case>.json）")
    p_sr.add_argument("--gold", required=True, help="gold pkl 路径")
    p_sr.add_argument("--out-json", default="data/normalized/score.json")
    p_sr.add_argument("--out-md", default="data/normalized/score.md")

    p_wb = sub.add_parser("workbench", help="Stage 7：多档对比 + 证据回溯 → 离线 HTML")
    p_wb.add_argument("--runs", action="append", required=True,
                      help="runs 目录（可重复多次，按顺序成多档）")
    p_wb.add_argument("--label", action="append", default=None,
                      help="自定义档位标签（可重复，与 --runs 按序对应；缺省=父目录/末段）")
    p_wb.add_argument("--gold", required=True, help="gold pkl 路径")
    p_wb.add_argument("--cases", default="", help="逗号分隔 case_id 列表（缺省=gold 全量）")
    p_wb.add_argument("--sort", choices=["none", "f1_asc", "f1_desc"], default="none",
                      help="按首档 F1 排序 traces（f1_asc=最差在前；缺省=原序）")
    p_wb.add_argument("--min-f1", type=float, default=None,
                      help="按首档 F1 下限过滤 traces（缺省=不限）")
    p_wb.add_argument("--max-f1", type=float, default=None,
                      help="按首档 F1 上限过滤 traces（缺省=不限）")
    p_wb.add_argument("--evidence", action="store_true", default=False,
                      help="用 doubao SKILL.md 知识池回填证据链（穴位→来源行号）")
    p_wb.add_argument("--strict", action="store_true", default=False,
                      help="evidence 用严格规则行口径（穴位须出现在 M2 规则行，非仅提到）；"
                           "需与 --evidence 联用")
    p_wb.add_argument("--out", default="data/normalized/workbench.html")

    p_bc = sub.add_parser("blind-cases",
                          help="盲区案对照表：拉出 runs 里 C0 主穴组 Jaccard=0（词表零命中）的案")
    p_bc.add_argument("--runs", required=True, help="runs 目录（含 <case>.json）")
    p_bc.add_argument("--gold", required=True, help="gold pkl 路径")
    p_bc.add_argument("--strict", action="store_true", default=False,
                      help="词表命中用严格规则行口径（非仅提到）")
    p_bc.add_argument("--out-md", default="data/normalized/blind_cases.md")
    p_cp = sub.add_parser("capability-profile",
                          help="能力画像：单列或多列对比（--runs 多次 + --label），纯离线数字底稿")
    p_cp.add_argument("--runs", action="append", required=True,
                      help="runs 目录（可重复多次，按序成多列；单列=传 1 次）")
    p_cp.add_argument("--label", action="append", default=None,
                      help="列标签（可重复，与 --runs 按序对应；缺省 col1/col2…）")
    p_cp.add_argument("--gold", required=True, help="gold pkl 路径")
    p_cp.add_argument("--tau", type=float, default=0.9, help="best-subset group-hit Jaccard 阈值")
    p_cp.add_argument("--top-n", type=int, default=10, help="缺口穴名 top N")
    p_cp.add_argument("--out", default="data/normalized/capability_profile.html")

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
    if a.cmd == "score-runs":
        return cmd_score_runs(root, a.runs, a.gold, a.out_json, a.out_md)
    if a.cmd == "workbench":
        case_list = [c.strip() for c in a.cases.split(",") if c.strip()] or None
        if case_list is None:
            import pickle
            case_list = list(pickle.load(open(a.gold, "rb"))["case_ids"])
        labels = a.label if a.label else None
        if labels and len(labels) != len(a.runs):
            print("[warn] --label 数(%d) ≠ --runs 数(%d)，多余按序号去重" % (len(labels), len(a.runs)))
        return cmd_workbench(root, a.runs, a.gold, case_list, a.out, labels,
                              sort=a.sort, min_f1=a.min_f1, max_f1=a.max_f1,
                              evidence=a.evidence, strict=a.strict)
    if a.cmd == "blind-cases":
        return cmd_blind_cases(root, a.runs, a.gold, a.out_md, strict=a.strict)
    if a.cmd == "capability-profile":
        return cmd_capability_profile(root, a.runs, a.gold, a.out,
                                       top_n=a.top_n, tau=a.tau, labels=a.label)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
