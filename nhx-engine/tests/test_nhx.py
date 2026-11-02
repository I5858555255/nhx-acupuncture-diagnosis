import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "src"))

from nhx import domain, knowledge, cases, audit  # noqa: E402


# ---------------------------------------------------------------- 域模型
def test_schema_export_five_draft202012():
    with tempfile.TemporaryDirectory() as d:
        paths = domain.export_schemas(d)
        assert len(paths) == 5
        for p in paths:
            s = json.load(open(p, encoding="utf-8"))
            assert s["$schema"] == "https://json-schema.org/draft/2020-12/schema"
            assert "x_nhx" in s and "stable_id_field" in s["x_nhx"]


def test_case_requires_id():
    with pytest.raises(Exception):
        domain.Case(case_id="")


def test_case_default_valid():
    c = domain.Case(case_id="66_01", symptoms_text="双腋下胀痛")
    assert c.status == domain.RecordStatus.VALID
    assert c.confidence is None


# ---------------------------------------------------------------- 知识导入
def test_import_skill_markdown_chinese_path(tmp_path):
    """中文路径 + 按行锚定导入，源文件不被改写。"""
    p = tmp_path / "教程_utf8.txt"
    p.write_text("水泉 治脚后跟痛\n\n地机 三皇组\n", encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    items = knowledge.import_skill_markdown(str(p))
    assert len(items) == 2
    assert items[0].knowledge_id == "ki_L1"
    assert items[0].body == "水泉 治脚后跟痛"
    assert p.read_text(encoding="utf-8") == before  # 源未改


def test_knowledge_id_deterministic(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("行一\n行二\n行三\n", encoding="utf-8")
    a = knowledge.import_skill_markdown(str(p))
    b = knowledge.import_skill_markdown(str(p))
    assert [x.knowledge_id for x in a] == [x.knowledge_id for x in b]  # 幂等


def test_import_json_quarantine(tmp_path):
    p = tmp_path / "records.json"
    p.write_text(json.dumps([{"knowledge_id": "k1", "body": "ok"}, {"body": "no-id-ok"}],
                            ensure_ascii=False), encoding="utf-8")
    items, quar = knowledge.import_json_records(str(p))
    assert len(items) == 2  # 无 id 的也给了确定性 id，不静默丢
    assert quar == []


# ---------------------------------------------------------------- 审计
def test_audit_duplicate_ids():
    items = [domain.KnowledgeItem(knowledge_id="ki_L1", body="x") for _ in range(3)]
    finds = audit.audit_duplicate_ids(items)
    assert len(finds) == 1 and finds[0].code == "DUP-ID" and finds[0].severity == "error"


def test_audit_broken_evidence():
    known = {"ki_L1"}
    ev_ok = domain.Evidence(evidence_id="ev_a", refers_to="ki_L1")
    ev_bad = domain.Evidence(evidence_id="ev_b", refers_to="ki_L999")
    finds = audit.audit_broken_evidence([ev_ok, ev_bad], known)
    assert len(finds) == 1 and finds[0].record_id == "ev_b"


def test_audit_enum_status():
    items = [domain.KnowledgeItem(knowledge_id="ki_L1", body="x")]
    assert audit.audit_enum_status(items) == []


def test_audit_source_hash_drift():
    baseline = {"a/b.txt": "deadbeef"}
    current = [{"path": "a/b.txt", "sha256": "deadbeef"},
               {"path": "a/c.txt", "sha256": "000000"}]
    finds = audit.audit_source_hash_drift(current, baseline)
    codes = {f.code for f in finds}
    assert "SRC-ADDED" in codes          # c.txt 新增（info）
    assert "SRC-DRIFT" not in codes      # b.txt 未漂移


# ---------------------------------------------------------------- 源不变证明
def test_importer_never_modifies_source(tmp_path):
    p = tmp_path / "教程_utf8.txt"
    p.write_text("水泉 治脚后跟痛\n", encoding="utf-8")
    before = audit.sha256_file(str(p))
    _ = knowledge.import_skill_markdown(str(p))
    assert audit.sha256_file(str(p)) == before


# ---------------------------------------------------------------- gold pkl
def test_gold_pkl_schema_guard(tmp_path):
    p = tmp_path / "bad.pkl"
    import pickle
    pickle.dump({"case_ids": ["1_01"], "results": {"1_01": {"gold_members": ["合谷"]}}},
                open(str(p), "wb"))
    ids, gold = cases.import_gold_pkl(str(p))
    assert ids == ["1_01"] and gold["1_01"] == ["合谷"]
    bad = tmp_path / "noid.pkl"
    pickle.dump({"foo": 1}, open(str(bad), "wb"))
    with pytest.raises(ValueError):
        cases.import_gold_pkl(str(bad))


# ---------------------------------------------------------------- CLI（dry-run 默认）
def test_cli_inventory_dry_run(tmp_path, monkeypatch, capsys):
    from nhx import cli
    # 造一个最小冻结根
    fr = tmp_path / "doubao-acupuncture-diagnosis"
    fr.mkdir()
    (fr / "SKILL.md").write_text("# v20.2\n水泉\n", encoding="utf-8")
    out = tmp_path / "out" / "manifest.json"
    rc = cli.cmd_inventory(str(tmp_path), str(out), dry_run=True)
    assert rc == 0
    assert not out.exists()  # dry-run 不写
    out.parent.mkdir(parents=True, exist_ok=True)
    rc2 = cli.cmd_inventory(str(tmp_path), str(out), dry_run=False)
    assert rc2 == 0 and out.exists()
    payload = json.load(open(out, encoding="utf-8"))
    assert payload["count"] >= 1
