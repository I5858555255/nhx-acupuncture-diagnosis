#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP3 L4 辨证层编码器（编码器1＝确定性词表，PREREG_WP3_L4 §1 冻结版）。

输入：诊断文本（已按 §1.1 截断到处方前）
输出：{
  "表里": "表"/"里"/"mixed"/"unspecified",
  "寒热": "寒"/"热"/"mixed"/"unspecified",
  "虚实": "虚"/"实"/"mixed"/"unspecified",
  "脏腑": [..], "六经": [..], "水痰瘀": {水:bool,痰:bool,瘀:bool}
}
否定词规则（§1.2）：阳性词前 6 字内出现 非/不/無/未 且紧贴 → 该词翻负。
"""
import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------- 词表（PREREG §1.2 冻结；全部书源：指南 §5.1–5.3 原文词） ----------
DIM = {
    "表里": {
        "pos": ["表", "皮毛", "絡", "络", "脉浮", "脈浮", "恶寒", "惡寒", "风寒", "風寒",
                "感冒", "伤寒", "傷寒", "太阳表", "太陽表"],
        "neg": ["脏", "臟", "腑", "里", "裏", "脉沈", "脈沈", "脉沉", "脈沉", "深"],
    },
    "寒热": {
        "pos": ["寒", "冷", "喜熱", "喜热", "清長", "清长", "白厚", "蒼白", "苍白",
                "淡黃", "淡黄", "清(白", "清白", "無熱", "无热", "寒多", "寒濕", "寒湿"],
        "neg": ["熱", "热", "赤", "黃", "黄", "黃乾", "黄乾", "渴飲冷", "渴饮冷",
                "紅", "红", "濕黃", "湿黄", "鮮紅", "鲜红", "但熱不寒", "但热不寒",
                "熱多", "热多", "發炎", "发炎", "炎証", "炎症"],
    },
    "虚实": {
        "pos": ["虚", "虛", "無力", "无力", "疲", "軟", "软", "酸", "不痛", "弱", "虧", "亏"],
        "neg": ["實", "实", "痛", "拒按", "腫", "肿", "脹", "胀", "硬", "滿", "满",
                "癥", "塊", "块", "堅", "坚"],
    },
}
NEG_PREFIX = ("非", "不", "無", "无", "未", "非表", "不寒", "不熱", "不虚", "不實")
ZANGFU = ["肝", "心", "脾", "肺", "肾", "腎", "胆", "膽", "胃", "大肠", "大腸",
          "小肠", "小腸", "膀胱", "三焦", "心包"]
# 归一：腎→肾、膽→胆、大腸→大肠、小腸→小肠
ZF_MAP = {"腎": "肾", "膽": "胆", "大腸": "大肠", "小腸": "小肠"}
LIUJING = ["太阳", "太陽", "阳明", "陽明", "少阳", "少陽", "太阴", "太陰",
           "少阴", "少陰", "厥阴", "厥陰"]
LJ_MAP = {"太陽": "太阳", "陽明": "阳明", "少陽": "少阳", "太陰": "太阴",
          "少陰": "少阴", "厥陰": "厥阴"}
SHUITANYU = {
    "水": ["水腫", "水肿", "積水", "积水", "水病", "浮腫", "浮肿", "水泛"],
    "痰": ["痰", "濕痰", "湿痰", "飲", "饮"],
    "瘀": ["瘀", "血塊", "血块", "瘀血", "經絡不通", "经络不通"],
}


def _negated(text, start, word_len):
    """词前 6 字内否定前缀（紧贴，间隔≤1 个非否定字）。"""
    pre = text[max(0, start - 6):start]
    for np_ in ("非", "不", "無", "无", "未"):
        j = pre.rfind(np_)
        if j >= 0 and len(pre) - j - 1 <= 1:
            return True
    return False


def _hits(text, words):
    found = []
    for w in words:
        start = 0
        while True:
            j = text.find(w, start)
            if j < 0:
                break
            start = j + len(w)
            found.append((w, j, _negated(text, j, len(w))))
    return found


def encode_dimension(text, dim):
    spec = DIM[dim]
    pos = _hits(text, spec["pos"])
    neg = _hits(text, spec["neg"])
    pos_eff = [h for h in pos if not h[2]]
    neg_eff = [h for h in neg if not h[2]]
    pos_flipped = [h for h in pos if h[2]]     # 阴性表述里出现 → 翻负
    neg_flipped = [h for h in neg if h[2]]
    score_pos = len(pos_eff) + len(neg_flipped) * 1.0
    score_neg = len(neg_eff) + len(pos_flipped) * 1.0
    if score_pos > 0 and score_neg > 0:
        return "mixed"
    if score_pos > 0:
        return {"表里": "表", "寒热": "寒", "虚实": "虚"}[dim]
    if score_neg > 0:
        return {"表里": "里", "寒热": "热", "虚实": "实"}[dim]
    return "unspecified"


def encode_zangfu(text):
    out = set()
    for w in ZANGFU:
        if w in text:
            out.add(ZF_MAP.get(w, w))
    return sorted(out)


def encode_liujing(text):
    out = set()
    for w in LIUJING:
        if w in text:
            out.add(LJ_MAP.get(w, w))
    return sorted(out)


def encode_shuitanyu(text):
    return {k: any(w in text for w in v) for k, v in SHUITANYU.items()}


def encode_diagnosis(text):
    """编码器1 总入口。"""
    t = text or ""
    return {
        "表里": encode_dimension(t, "表里"),
        "寒热": encode_dimension(t, "寒热"),
        "虚实": encode_dimension(t, "虚实"),
        "脏腑": encode_zangfu(t),
        "六经": encode_liujing(t),
        "水痰瘀": encode_shuitanyu(t),
    }


# ---------- raw / scrub（PREREG §2） ----------
SCRUB_PAT = re.compile(
    r"[（(]（?(?:師曰|倪師|老師曰|師云|倪师|师曰|老師)(?:…|……)?[^）)]*[）)]", re.S)


def scrub(text):
    t = text
    for _ in range(3):  # 嵌套括注多轮剥离
        t2 = re.sub(r"[（(](?:師曰|倪師|老師曰|師云|倪师|师曰|老師)[^（）()]*[）)]", "", t)
        t2 = re.sub(r"[（(]師[^（）()]*?）", "", t2)
        if t2 == t:
            break
        t = t2
    return t


# ---------- micro-F1（多标签，方案 §2 L4） ----------
def micro_f1(golds, preds):
    """golds/preds: list of frozenset（同序配对）；micro＝全案求和后统一算。"""
    tp = fp = fn = 0
    for g, p in zip(golds, preds):
        g, p = set(g), set(p)
        tp += len(g & p)
        fp += len(p - g)
        fn += len(g - p)
    r = tp / (tp + fn) if (tp + fn) else 0.0
    p_ = tp / (tp + fp) if (tp + fp) else 0.0
    return round(2 * p_ * r / (p_ + r), 4) if (p_ + r) else 0.0


def cohens_kappa(a, b, n_categories=4):
    """Cohen κ（4 类：阳/阴/mixed/unspecified）。"""
    n = len(a)
    if n == 0:
        return None
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    # 边缘概率
    cats = ["阳", "阴", "mixed", "unspecified"]

    def _map(v):
        if v in ("表", "里", "寒", "热", "虚", "实"):
            return "阳" if v in ("里", "热", "实", "表") else "阴"
        if v in ("mixed", "unspecified"):
            return v
        return "unspecified"

    aa = [_map(x) for x in a]
    bb = [_map(x) for x in b]
    po = sum(1 for x, y in zip(aa, bb) if x == y) / n
    pa = {}
    pe = 0.0
    for c in cats:
        pa[c] = (aa.count(c) + bb.count(c)) / (2 * n)
        pe += pa[c] ** 2
    if pa.get("阳", 0) == 0 and pa.get("阴", 0) == 0:
        return None
    return round((po - pe) / (1 - pe), 4) if pe < 1 else 1.0

if __name__ == "__main__":
    cases = [
        # 盲腸 不在冻结 12 脏腑词表 → 脏腑=[]（词表缺口，WP3 报告如实登记）
        ("慢性盲腸炎、腹膜炎", {"脏腑": [], "六经": [], "水痰瘀": {"水": False}}),
        ("右腎變形、腎家寒濕、骨傷、尺脈無力。",
         {"脏腑": ["肾"], "虚实": "虚", "寒热": "寒", "水痰瘀": {"水": False}}),
        # 寒多熱少：寒(pos) 与 熱(neg) 同现 → mixed（确定性词表按字面，不定量"多/少"）
        ("太陽表症, 寒多熱少", {"表里": "表", "寒热": "mixed", "六经": ["太阳"]}),
        ("陽明、但熱不寒", {"寒热": "热", "六经": ["阳明"]}),
    ]
    for text, expect in cases:
        got = encode_diagnosis(text)
        for k, v in expect.items():
            if isinstance(v, dict):
                for kk, vv in v.items():
                    assert got[k][kk] == vv, (text, k, kk, got)
            elif isinstance(v, list):
                assert got[k] == v, (text, k, got, expect)
            else:
                assert got[k] == v, (text, k, got[k], v)
    print("encoder self-check 4/4 PASS")
