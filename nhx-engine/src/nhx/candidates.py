"""WP4 确定性候选层（Arm-C，PREREG_WP4_ArmC §3 冻结参数）。

症状文本 →（简繁归一 + 书源触发词表）→ 匹配 知识条目「主治/记忆/规则」行、
特效库、治则手法库 → 候选穴（带行号、触发词、层别）。
LLM 只能在候选集内选择/裁剪；清单外的穴必须附原书行号（越界判定由调用方做）。

设计约束（方案 §5 WP4 + N2）：
- 全部触发词来自书源文件（知识条目/特效库/治则手法库），不得含 86 案 gold/案号/症状原文片段；
- 确定性：同一输入 + 同一 N 输出同一候选集（无随机）；
- N 由调用方预注册冻结（PREREG：N=15）。
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from typing import Any

# 繁→简字符映射（归一层；仅常见异体，书源两侧共用；映射值≠键才入表）
T2S = {
    "腫": "肿", "熱": "热", "瀉": "泻", "痺": "痹", "瘧": "疟", "風": "风",
    "嘔": "呕", "脹": "胀", "竅": "窍", "癱": "瘫", "瘡": "疮", "癰": "痈",
    "瘀": "瘀", "癇": "痫", "澀": "涩", "噦": "呃", "濕": "湿", "虛": "虚",
    "實": "实", "脈": "脉", "經": "经", "絡": "络", "臟": "脏", "膽": "胆",
    "腎": "肾", "腸": "肠", "頭": "头", "腳": "脚", "氣": "气", "血": "血",
    "淋": "淋", "喘": "喘", "痰": "痰", "痛": "痛", "寒": "寒",
}
_T2S_MAP = str.maketrans({k: v for k, v in T2S.items() if k != v})


def normalize_text(s: str) -> str:
    """简繁归一（仅字符级映射，不改词形）。"""
    return (s or "").translate(_T2S_MAP)


@dataclass(frozen=True)
class TriggerRule:
    """一条书源触发规则：触发词 → 候选穴（层别 + 行号锚）。"""
    trigger: str          # 归一化后的触发词（长度 ≥2）
    point: str            # 候选穴名（规范名）
    layer: str            # 四层模板层别：对症 / 特效奇穴 / 俞募背俞 / 八脉交会
    source: str           # 来源定位（文件 L 行号 或 库条目号）
    raw: str = ""         # 原文片段（供行号回溯）


@dataclass
class CandidateSet:
    """一案的候选穴集合（确定性排序）。"""
    case_text: str
    ranked: list = field(default_factory=list)  # [(point, hits, layer, sources[])]
    n_capped: int | None = None

    def top_n(self, n: int) -> list[str]:
        return [p for p, _h, _l, _s in self.ranked[:n]]

    def contains(self, point: str) -> bool:
        return any(p == point for p, _h, _l, _s in self.ranked)


def _find_points(text: str, vocab_sorted: list[str]) -> list[str]:
    """在文本中定位词表穴名（长名优先，避免截断误配）。"""
    found: list[str] = []
    used = [False] * len(text)
    for name in vocab_sorted:
        start = 0
        while True:
            j = text.find(name, start)
            if j < 0:
                break
            if all(not used[j + o] for o in range(len(name))):
                found.append(name)
                for o in range(len(name)):
                    used[j + o] = True
            start = j + 1
    return found


def _split_sym(text: str) -> list[str]:
    out = []
    for x in re.split(r"[、；;，「」\"“””]+", text):
        x = x.strip()
        if len(x) >= 2:
            out.append(x)
    return out


def _load_ki_rules(ki_path: str, point_vocab: list[str]) -> list[TriggerRule]:
    """知识条目 → 主治行 / 记忆 / 规则 行的触发规则。"""
    rules: list[TriggerRule] = []
    lines = io.open(ki_path, encoding="utf-8").read().splitlines()
    vocab = sorted(set(point_vocab), key=len, reverse=True)
    SYM_PAT = re.compile(r"(痛|肿|麻|抽|喘|咳|不|病|症|寒|热|湿|虚|实|吐|泻|"
                         r"淋|失|痒|红|出血|失眠|便秘|水|尿|便|汗|眠|癢)")
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        m = re.match(r"^-*\s*【知识点】\s*(\S{1,6}?)主治[:：]\s*(.+)", s)
        if m:
            pt = m.group(1).rstrip("穴")
            for t in _split_sym(m.group(2)):
                rules.append(TriggerRule(normalize_text(t), pt, "对症",
                                         "知识条目 L%d" % i, s))
            continue
        m2 = re.match(r"^-*\s*【(记忆|规则)】\s*(.+)", s)
        if m2:
            body = m2.group(2)
            pts = _find_points(body, vocab)
            if not pts:
                continue
            rest = body
            for p in pts:
                rest = rest.replace(p, "")
            sym_cands = [normalize_text(x) for x in _split_sym(rest) if SYM_PAT.search(x)][:4]
            for t in sym_cands:
                for p in pts:
                    rules.append(TriggerRule(t, p, "对症",
                                              "知识条目 L%d（%s）" % (i, m2.group(1)), s))
    return rules


def _load_lib_rules(tx_path: str, tz_path: str,
                    point_vocab: list[str]) -> list[TriggerRule]:
    """特效库 / 治则手法库 → 触发词（k 关键词 + diag 片段）→ 候选穴（plan 内词表穴名）。"""
    rules: list[TriggerRule] = []
    vocab = sorted(set(point_vocab), key=len, reverse=True)

    def add(fname: str, arr: list[dict[str, Any]], layer: str):
        for j, e in enumerate(arr, 1):
            trig = [normalize_text(k) for k in (e.get("k") or []) if isinstance(k, str)]
            diag = normalize_text(e.get("diag") or "")
            trig += [normalize_text(x) for x in _split_sym(diag)]
            plan_pts = _find_points(e.get("plan") or "", vocab)
            body = json.dumps(e, ensure_ascii=False)[:200]
            for t in trig:
                if len(t) < 2:
                    continue
                for p in plan_pts:
                    rules.append(TriggerRule(t, p, layer,
                                              "%s 第%d条（%s）" % (fname, j, e.get("title", "")), body))
    add("特效库", json.load(io.open(tx_path, encoding="utf-8")), "特效奇穴")
    add("治则手法库", json.load(io.open(tz_path, encoding="utf-8")), "特效奇穴")
    return rules


def build_rule_index(ki_path: str, tx_path: str, tz_path: str,
                     point_vocab: list[str]) -> list[TriggerRule]:
    return (_load_ki_rules(ki_path, point_vocab)
            + _load_lib_rules(tx_path, tz_path, point_vocab))


def generate_candidates(case_text: str, rules: list[TriggerRule], n: int) -> CandidateSet:
    """确定性候选生成：归一化输入 → 触发词子串匹配 → 计数排序 → 前 N。

    排序键：(命中数降序, 层别优先级, 穴名长度降序, 穴名)——全确定性、可复现。
    """
    norm = normalize_text(case_text)
    hit: dict[str, set] = {}
    layer_of: dict[str, str] = {}
    src_of: dict[str, list] = {}
    prio = {"对症": 0, "特效奇穴": 1, "俞募背俞": 2, "八脉交会": 3}
    for r in rules:
        if r.trigger and r.trigger in norm:
            hit.setdefault(r.point, set()).add(r.trigger)
            cur = layer_of.get(r.point)
            if cur is None or prio.get(r.layer, 9) < prio.get(cur, 9):
                layer_of[r.point] = r.layer
            src_of.setdefault(r.point, []).append(r.source)
    ranked = [(p, len(trigs), layer_of.get(p, "对症"), sorted(set(src_of.get(p, []))))
              for p, trigs in hit.items()]
    ranked.sort(key=lambda x: (-x[1], prio.get(x[2], 9), -len(x[0]), x[0]))
    return CandidateSet(case_text=norm, ranked=ranked, n_capped=n)
