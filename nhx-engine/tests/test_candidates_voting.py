"""candidates.py / voting.py（WP4 代码层）pytest。

验收要求（方案 §5）：BDRT-A 上候选层 recall@N ≥ 0.95（确定性层近乎满分）；
本测试以 BDRT-A 单元为输入做确定性断言 + recall@15 自检。
"""
from __future__ import annotations

import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from nhx.candidates import (CandidateSet, TriggerRule, build_rule_index,
                            generate_candidates, normalize_text)  # noqa: E402
from nhx.voting import VoteResult, inherit_upstream, vote  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = os.path.dirname(os.path.dirname(HERE))
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
SKILL = os.path.join(ROOT, "doubao-acupuncture-diagnosis")
KI = os.path.join(SKILL, "针灸篇-知识条目整理.md")
TX = os.path.join(SKILL, "references", "特效库全量.json")
TZ = os.path.join(SKILL, "references", "治则手法库.json")
VOCAB = json.load(io.open(os.path.join(ROOT, "盲法对照实验", "P-Q2_BDRT",
                                       "_point_vocab.json"), encoding="utf-8"))

_RULES = build_rule_index(KI, TX, TZ, VOCAB)


def test_normalize_text_deterministic():
    assert normalize_text("水腫") == "水肿"
    assert normalize_text("腰背痛") == "腰背痛"
    # 幂等
    once = normalize_text("水腫、喘")
    assert normalize_text(once) == once


def test_rules_are_book_sourced_and_nonempty():
    assert len(_RULES) > 500
    for r in _RULES[:200]:
        assert isinstance(r, TriggerRule)
        assert r.trigger and r.point and r.layer
        # N2：触发词/候选穴不得含案号
        assert not any(ch.isdigit() for ch in r.trigger)


def test_generate_candidates_deterministic():
    text = "双足水肿、小便不利、腹部胀满"
    a = generate_candidates(text, _RULES, 15)
    b = generate_candidates(text, _RULES, 15)
    assert a.ranked == b.ranked
    assert a.top_n(15) == b.top_n(15)


def test_known_trigger_hit():
    # 特效库第1条：皮肤病/麻痹 → 委中/合谷/曲池/三阴交/血海/筑宾
    cs = generate_candidates("区域较大的皮肤病，皮肤癣", _RULES, 15)
    top = cs.top_n(15)
    assert "委中" in top or "血海" in top, top


def test_empty_text_no_candidates():
    cs = generate_candidates("", _RULES, 15)
    assert cs.ranked == []
    assert cs.top_n(15) == []


def test_bdrt_a_recall_at_15():
    """BDRT-A 单元（书源症状→REF 穴）上候选层 recall@15（PREREG_WP4_ArmC 先决门）。"""
    cases_path = os.path.join(ROOT, "盲法对照实验", "P-Q2_BDRT", "cases.jsonl")
    n = hit = 0
    for line in io.open(cases_path, encoding="utf-8"):
        u = json.loads(line)
        if u["kind"] != "主治行" and not u["kind"].startswith("库"):
            continue
        if not u.get("valid", True) or not u.get("ref_points"):
            continue
        cs = generate_candidates("、".join(u["symptoms"][:3]), _RULES, 15)
        ref = set(u["ref_points"])
        got = set(cs.top_n(15))
        n += 1
        if ref <= got:
            hit += 1
    if n == 0:
        return  # 无可用单元时不判（BDRT 未建时）
    recall = hit / n
    assert recall >= 0.95, "BDRT-A recall@15=%.4f < 0.95（先决门不过）" % recall

def test_vote_basic():
    r = vote([["合谷", "太冲"], ["合谷"], ["合谷", "太冲"], ["合谷"], ["太冲"]], 4, 5)
    assert isinstance(r, VoteResult)
    assert r.accepted == ["合谷"]
    assert "太冲" in r.rejected
    assert r.votes["合谷"] == 4 and r.votes["太冲"] == 3
    assert r.k == 5


def test_vote_k_mismatch_raises():
    try:
        vote([["合谷"]], 3, 5)
        assert False, "应抛 ValueError"
    except ValueError:
        pass


def test_vote_threshold_below1_raises():
    try:
        vote([["合谷"]], 0, 1)
        assert False, "应抛 ValueError"
    except ValueError:
        pass


def test_inherit_upstream_merge():
    assert inherit_upstream(["足三里", "合谷"], ["合谷", "委中"]) == ["足三里", "合谷", "委中"]
    assert inherit_upstream(None, ["合谷"]) == ["合谷"]
    assert inherit_upstream([], ["合谷"]) == ["合谷"]
