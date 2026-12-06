#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP2 BDRT（Book-Derived Rule Test）构建器 —— 方案 §5 WP2。

三类测试单元（全部书源、行号锚定、确定性）：
  BDRT-A 规则单元：知识条目「X主治：…」/【记忆】/【规则】行 + 特效库/治则手法库
          diag/plan 对 → (症状短语, REF 穴位集, 行号, 章)
  BDRT-B 教学病例段：教程_utf8.txt 段落自动初筛（"病人/有人/一個" + 刺/下針/灸 + ≥1 穴名）
  BDRT-C 禁忌/安全/手法：知识条目/指南/库中的 禁/忌/不灸/安全 明文行 → 必备条目清单
输出：cases.jsonl（含变体、章、来源行号、N2 lint 结果）+ 统计 + dev/locked 切分
切分（预注册）：8 组 = 知识条目 6 章 + 特效库 + 治则手法库；前 5 组 dev、后 3 组 locked-test
（locked 组 SHA-256 固化，仅 WP5 用一次）。N2：变体不得含答案穴名（自动 lint，命中即该单元作废）。
"""
import io
import json
import os
import re
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = None
_d = HERE
for _ in range(12):
    if os.path.isdir(os.path.join(_d, "doubao-acupuncture-diagnosis")):
        ROOT = _d
        break
    _d = os.path.dirname(_d)
assert ROOT
KI = os.path.join(ROOT, "doubao-acupuncture-diagnosis", "针灸篇-知识条目整理.md")
TUT = os.path.join(ROOT, "doubao-acupuncture-diagnosis", "教程_utf8.txt")
REFS = os.path.join(ROOT, "doubao-acupuncture-diagnosis", "references")
VOCAB = json.load(io.open(os.path.join(HERE, "_point_vocab.json"), encoding="utf-8"))
# 按长度降序匹配（长名优先，避免 委中 命中 委中求 之类的截断）
VOCAB_SORT = sorted(VOCAB, key=len, reverse=True)

# ---------- 章节映射（知识条目） ----------
ki_lines = io.open(KI, encoding="utf-8").read().splitlines()
chap_of_line = {}
cur_chap = None
for i, l in enumerate(ki_lines, 1):
    m = re.match(r"#\s+(第[一二三四五六七八九十]+章.*)", l)
    if m:
        cur_chap = m.group(1)
    chap_of_line[i] = cur_chap or "序"

# ---------- 同义/口语变体（确定性映射；不含答案穴名） ----------
COLLOQ = [
    ("小便不利", "尿不出来"), ("尿不出", "尿不出来"), ("小便不利", "排尿困难"),
    ("大便不利", "拉不出来"), ("便秘", "拉便便困难"), ("腹堅如鼓", "肚子胀得像鼓"),
    ("腹堅如鼓", "肚子硬胀"), ("水肿", "身上肿起来"), ("水腫", "身上肿起来"),
    ("抽搐", "抽筋"), ("抽筋", "腿抽筋"), ("頭痛", "头痛"), ("头痛", "头疼"),
    ("失眠", "睡不着"), ("嗜睡", "一直想睡"), ("腹痛", "肚子痛"), ("腰痛", "腰痠痛"),
    ("肩痛", "肩膀痛"), ("胸痛", "胸口痛"), ("口乾", "口干"), ("口渴", "嘴巴干渴"),
    ("咳", "咳嗽"), ("喘", "气不够喘"), ("耳鸣", "耳朵响"), ("耳鳴", "耳朵里响"),
    ("目赤", "眼睛红"), ("目赤", "眼红"), ("鼻衄", "流鼻血"), ("流鼻血", "鼻子出血"),
    ("盗汗", "睡着流汗"), ("盗汗", "睡汗"), ("自汗", "没动也出汗"), ("自汗", "虚汗"),
    ("五更泻", "天亮拉肚子"), ("遗尿", "尿床"), ("尿床", "小便失禁"),
]
# 繁→简小表（仅 BDRT 变体用）
T2S = {"水腫": "水肿", "頭": "头", "痛": "痛", "肩": "肩", "腰": "腰", "汗": "汗",
       "血": "血", "腫": "肿", "風": "风", "風": "风", "痰": "痰"}

def make_variants(symptom_text):
    """两条确定性变体：① 口语替换 ② 繁简混写。均不得含答案穴名（调用方再 lint）。"""
    v1 = symptom_text
    for a, b in COLLOQ:
        if a in v1:
            v1 = v1.replace(a, b)
            break
    if v1 == symptom_text:
        v1 = "有人主诉：%s" % symptom_text[:20]
    v2 = re.sub(r"[水腫頭痛腰肩血汗風痰]", lambda m: T2S.get(m.group(0), m.group(0)),
                symptom_text)
    if v2 == symptom_text:
        v2 = "（口述）" + symptom_text[:20]
    return v1, v2


def lint_variant(variant, ref_points, case_no_pattern=r"\b\d{1,3}_\d{2}\b"):
    """N2 lint：变体不得含答案穴名、案号。返回命中列表。"""
    hits = [p for p in ref_points if p in variant]
    if re.search(case_no_pattern, variant):
        hits.append("__case_no__")
    return hits


def find_points(text):
    """在文本中定位词表穴名（长名优先），返回 [穴名, 位置]。"""
    found = []
    used = [False] * len(text)
    for name in VOCAB_SORT:
        start = 0
        while True:
            j = text.find(name, start)
            if j < 0:
                break
            if all(not used[j + o] for o in range(len(name))):
                found.append((name, j))
                for o in range(len(name)):
                    used[j + o] = True
            start = j + 1
    return [n for n, _ in found]


# ================= BDRT-A：规则单元 =================
units_a = []
# A-1 知识条目 主治/记忆/规则 行
for i, l in enumerate(ki_lines, 1):
    m = re.match(r"^-*\s*【知识点】\s*(\S{1,6}?)主治[:：]\s*(.+)", l.strip())
    if m:
        pt = m.group(1).rstrip("穴")
        rest = m.group(2)
        syms = [s.strip() for s in re.split(r"[、；;，]", rest) if s.strip()]
        pts = [pt] + [p for p in find_points(rest) if p != pt]
        if syms and pts:
            units_a.append({"id": "A_ki_L%d" % i, "chapter": chap_of_line[i],
                            "symptoms": syms, "ref_points": sorted(set(pts)),
                            "source": "知识条目 L%d" % i, "line": i,
                            "kind": "主治行"})
    m2 = re.match(r"^-*\s*【(记忆|规则)】\s*(.+)", l.strip())
    if m2:
        body = m2.group(2)
        pts = find_points(body)
        # 症状侧：去掉穴名后的剩余内容须有 ≥2 字症状词
        rest = body
        for p in pts:
            rest = rest.replace(p, "")
        STOP = re.compile(r"^(就|在|的|了|等|之|而|且|或|及|与|和|不|无|可|以|当|时|若|则|即|并|并$|再|又|仍|先|后|为|于|将|把|被)$")
        sym_cands = [s2.strip() for s2 in re.split(r"[、；;，「」\"”“]+", rest)
                     if len(s2.strip()) >= 2 and not STOP.match(s2.strip())]
        sym_cands = [s2 for s2 in sym_cands if s2 in ("放血","艾灸") or re.search(r"(痛|腫|肿|麻|抽|喘|咳|不|病|症|风|寒|热|湿|虚|实|吐|泻|淋|失|痒|红|出血|失眠|便秘)", s2) or len(s2) >= 4]
        # 排除纯定位描述（无主/治/痛/肿等谓词词的行不入 A）
        if pts and sym_cands and re.search(r"(主|痛|腫|肿|麻|抽|喘|咳|淋|泄|痢|不(?:利|出)|失(?:禁|眠)|风|寒|热)", rest):
            units_a.append({"id": "A_ki_rule_L%d" % i, "chapter": chap_of_line[i],
                            "symptoms": sym_cands[:3], "ref_points": sorted(set(pts)),
                            "source": "知识条目 L%d（%s）" % (i, m2.group(1)), "line": i,
                            "kind": "记忆/规则行"})
# A-2 特效库 / 治则手法库
for fname, tag in (("特效库全量.json", "特效库"), ("治则手法库.json", "治则手法库")):
    arr = json.load(io.open(os.path.join(REFS, fname), encoding="utf-8"))
    for j, e in enumerate(arr, 1):
        diag = (e.get("diag") or "").strip()
        plan = (e.get("plan") or "").strip()
        pts = find_points(plan)
        syms = [s.strip() for s in re.split(r"[、；;，]", diag) if s.strip()]
        if pts and syms:
            units_a.append({"id": "A_%s_%d" % (tag, j), "chapter": tag,
                            "symptoms": syms, "ref_points": sorted(set(pts)),
                            "source": "%s 第%d条（%s）" % (tag, j, e.get("title", "")),
                            "line": None, "kind": "库diag/plan"})

# 变体 + N2 lint
for u in units_a:
    base = "、".join(u["symptoms"][:3])
    v1, v2 = make_variants(base)
    bad1 = lint_variant(v1, u["ref_points"])
    bad2 = lint_variant(v2, u["ref_points"])
    u["variants"] = [v1, v2]
    u["n2_lint_fail"] = sorted(set(bad1) | set(bad2))
    if u["n2_lint_fail"]:
        u["valid"] = False
    else:
        u["valid"] = True
    if len(u["ref_points"]) < 1:
        u["valid"] = False

# ================= BDRT-B：教程教学病例段（自动初筛） =================
tut_lines = io.open(TUT, encoding="utf-8").read().splitlines()
para_pat = re.compile(r"(病人|有人|一個|一个|有位|某)")
act_pat = re.compile(r"(下(?:针|針)|刺|灸|針治|扎)")
paras_b = []
for idx, line in enumerate(tut_lines, 1):
    s = line.strip()
    if not s or len(s) < 15:
        continue
    if para_pat.search(s) and act_pat.search(s):
        pts = find_points(s)
        paras_b.append({"line": idx, "text": s, "points": pts,
                        "chapter": "教程正文", "n_points": len(pts)})
valid_b = [p for p in paras_b if len(p["points"]) >= 2]
# B 单元：段内 症状=段文（去穴名）、REF=段内穴名
units_b = []
for p in valid_b:
    rest = p["text"]
    for x in p["points"]:
        rest = re.sub(r"[「“”『]\s*%s\s*[」””』]" % re.escape(x), "", rest)
        rest = rest.replace(x, "")
    rest = re.sub(r"[「“”]{2,}", "", rest)
    if len(rest.strip()) < 8:
        continue
    u = {"id": "B_tut_L%d" % p["line"], "chapter": "教程正文",
         "symptoms": [rest[:120]], "ref_points": sorted(set(p["points"])),
         "source": "教程 L%d" % p["line"], "line": p["line"],
         "kind": "教学病例段"}
    u["variants"] = [rest[:60], "（复述）" + rest[:40]]
    bad = set()
    for v in u["variants"]:
        bad |= set(lint_variant(v, u["ref_points"]))
    u["n2_lint_fail"] = sorted(bad)
    u["valid"] = not bad and len(u["ref_points"]) >= 1
    units_b.append(u)

# ================= BDRT-C：禁忌/安全/手法 =================
C_PAT = re.compile(r"(禁忌|不灸|忌灸|禁针|禁針|不可灸|危险|禁止|不得|不宜|安全)")
units_c = []
for i, l in enumerate(ki_lines, 1):
    s = l.strip()
    if not s.startswith("-"):
        continue
    if C_PAT.search(s) and re.search(r"[\u4e00-\u9fff]{2,}", s):
        pts = find_points(s)
        req = pts or None
        units_c.append({"id": "C_ki_L%d" % i, "chapter": chap_of_line[i],
                        "statement": s, "required_points": sorted(set(pts)),
                        "source": "知识条目 L%d" % i, "line": i, "kind": "禁忌/安全明文"})
# 指南 第九篇 安全与禁忌
gl = io.open(os.path.join(REFS, "诊断与针灸实施指南.md"), encoding="utf-8").read().splitlines()
gi = os.path.join(REFS, "诊断与针灸实施指南.md")
in_sec9 = False
for i, l in enumerate(gl, 1):
    if l.startswith("## 第九篇"):
        in_sec9 = True
    elif l.startswith("## ") and in_sec9:
        break
    if in_sec9 and C_PAT.search(l) and len(l.strip()) >= 6:
        units_c.append({"id": "C_guide_L%d" % i, "chapter": "指南第九篇",
                        "statement": l.strip(), "required_points": find_points(l),
                        "source": "指南 L%d" % i, "line": i, "kind": "禁忌/安全明文"})

# ================= 输出 + dev/locked 切分 =================
DEV_CHAPS = {"第一章 针灸的使用时机", "第二章 针灸穴位丈量方法",
             "第三章 十二经纳天干地支与十二正经井荣俞原经合",
             "第四章 十二经络与奇经八脉简介", "第五章 奇经八脉与针刺法"}
LOCKED_CHAPS = {"第六章 针灸治症系列", "特效库", "治则手法库"}

def split(u):
    ch = u.get("chapter", "")
    if ch in DEV_CHAPS:
        return "dev"
    if ch in LOCKED_CHAPS:
        return "locked"
    if ch == "教程正文" or ch.startswith("教程"):
        # 教程段：按行号奇偶确定性切 2/3 dev
        return "dev" if (u.get("line") or 0) % 3 != 0 else "locked"
    if ch.startswith("指南"):
        return "locked"
    return "dev"

out_units = []
for u in units_a + units_b + units_c:
    u["split"] = split(u)
    out_units.append(u)

sha = hashlib.sha256()
with io.open(os.path.join(HERE, "cases.jsonl"), "w", encoding="utf-8",
             newline="\n") as f:
    for u in out_units:
        rec = json.dumps(u, ensure_ascii=False)
        f.write(rec + "\n")
        sha.update((rec + "\n").encode("utf-8"))

stats = {
    "total_units": len(out_units),
    "A": {"n": len(units_a), "valid": sum(1 for u in units_a if u.get("valid"))},
    "B": {"n_screened": len(paras_b), "n_valid": sum(1 for u in units_b if u.get("valid"))},
    "C": {"n": len(units_c)},
    "n2_lint_fail_A": sum(1 for u in units_a if u.get("n2_lint_fail")),
    "dev_units": sum(1 for u in out_units if u["split"] == "dev"),
    "locked_units": sum(1 for u in out_units if u["split"] == "locked"),
    "locked_sha256_prefix": sha.hexdigest()[:16],
}
# 锁定集 SHA 固化（仅 locked）
sha_l = hashlib.sha256()
for u in out_units:
    if u["split"] == "locked":
        sha_l.update((json.dumps(u, ensure_ascii=False) + "\n").encode("utf-8"))
stats["locked_set_sha256"] = sha_l.hexdigest()
json.dump(stats, io.open(os.path.join(HERE, "stats.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
io.open(os.path.join(HERE, "locked_set.sha256"), "w", encoding="utf-8",
        newline="\n").write(stats["locked_set_sha256"] + "\n")
print(json.dumps(stats, ensure_ascii=False, indent=1))
print("A 样:", json.dumps([u for u in units_a if u.get('valid')][:2], ensure_ascii=False)[:400])
print("B 样:", json.dumps(units_b[:1], ensure_ascii=False)[:300])
print("C 样:", json.dumps(units_c[:1], ensure_ascii=False)[:300])
