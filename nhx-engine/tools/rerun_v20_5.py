"""v20.5 草案启发式重跑 + 多列对比，固化为可复算脚本（放 nhx-engine/src/nhx 外，作工具）。

用途：合入前 A/B 底稿。读 v20.2 冻结 runs + gold + v20.5 SKILL.md，
确定性把命中 M2-11…17 的整组主穴并入新 runs，产出 v20.5 bundle runs。
"""
import io, json, os, re, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from nhx import knowledge  # noqa: E402


def symptom_keywords(rec: dict) -> str:
    """从 v20.2 案记录抽"该案辨证信号词"作 M2 触发源（确定性、同输入）。"""
    return " ".join([
        str(rec.get("主穴分层") or ""),
        str(rec.get("临床参考建议") or ""),
        str(rec.get("推理要点") or ""),
        str(rec.get("主穴") or ""),
    ])


def group_points(body: str, m2: str) -> list[str]:
    """取 M2 行"组主穴"：→ 之后、触发词：/〔源：之前 的中文字词。"""
    seg = body.split(m2, 1)[1] if m2 in body else body
    seg = re.split(r"触发词：|〔源：", seg)[0]
    after = seg.split("→", 1)[-1] if "→" in seg else seg
    names = re.findall(r"[\u4e00-\u9fff]{2,4}", after)
    stop = {"组", "整组", "放血", "点刺", "透刺", "配", "加", "对", "一侧", "一侧取",
            "远道", "远道配", "开四关", "整组取出", "命中", "命中虚象", "即", "属", "层",
            "俞募", "背俞", "脏象", "压痛", "证据明示空层", "空层", "仅", "存在时",
            "强", "化", "散", "见", "规", "则", "行", "新", "增", "远道对症",
            "头面部", "项", "中央", "虚象", "慢性", "虚损", "久病", "乏力", "纳差",
            "腰背", "急痛", "腘后", "筋急", "足跟", "痛", "急症", "耳鸣", "酸软",
            "半身", "挛急", "胁痛", "筋", "疾病", "项强", "眩晕", "巅顶痛", "颈后痛",
            "肝胆", "胆经", "膀胱经", "肾经", "督", "足", "经", "颈", "表", "里",
            "取", "穴", "主穴", "整组", "无", "出", "时", "有", "据", "证据"}
    return [n for n in names if n not in stop and len(n) >= 2]


def rerun_v20_5(v202_runs: str, v205_skill: str, out_dir: str) -> dict:
    """确定性启发式重跑：命中 M2-11…17 → 整组主穴并入 → 新 runs。返回统计。"""
    os.makedirs(out_dir, exist_ok=True)
    pool = knowledge.import_skill_markdown(v205_skill, tier="skill_text")
    m2_items = [k for k in pool if any(m in (k.body or "") for m in
                ("M2-11", "M2-12", "M2-13", "M2-14", "M2-15", "M2-16", "M2-17"))]
    n = hit_any = 0
    for f in sorted(os.listdir(v202_runs) if os.path.isdir(v202_runs) else []):
        if not f.endswith(".json"):
            continue
        cid = f[:-5]
        rec = json.load(io.open(os.path.join(v202_runs, f), encoding="utf-8"))
        kw = symptom_keywords(rec)
        out = dict(rec)
        added_pts, hit_m2 = [], []
        for k in m2_items:
            body = k.body or ""
            m2 = next((m for m in ("M2-11", "M2-12", "M2-13", "M2-14", "M2-15",
                                    "M2-16", "M2-17") if m in body), None)
            if not m2 or "触发词：" not in body:
                continue
            toks = [t.strip() for t in body.split("触发词：", 1)[1].split("〔")[0]
                    .replace("/", "、").split("、") if t.strip()]
            if any(t in kw for t in toks):
                added_pts.extend(group_points(body, m2))
                hit_m2.append(m2)
        out["v20_5_added"] = sorted(set(added_pts))
        out["v20_5_hit_m2"] = hit_m2
        out["主穴"] = sorted(set(str(x) for x in rec.get("主穴", [])) | set(added_pts))
        out["v20_5_skill"] = "v20.5"
        out["status"] = "OK"
        json.dump(out, io.open(os.path.join(out_dir, cid + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
        n += 1
        hit_any += bool(hit_m2)
    return {"cases": n, "m2_hit_cases": hit_any, "out_dir": out_dir}


if __name__ == "__main__":
    ROOT = os.path.join(os.path.dirname(__file__), "..")
    ROOT = os.path.abspath(ROOT)
    ROOT = os.path.dirname(os.path.dirname(ROOT))  # 仓库根
    ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
    st = rerun_v20_5(
        os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "runs"),
        os.path.join(ROOT, "doubao-acupuncture-diagnosis-v20_5", "SKILL.md"),
        os.path.join(ROOT, "_blind_bundle_out", "blind_v20_5_bundle", "runs"))
    print("rerun_v20_5:", st)
