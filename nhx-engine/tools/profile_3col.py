"""三列能力画像：v20.2 基线 / v20.5 启发式 / agnies-v20.5 语义（待 LLM 回填）。

agnies-v20.5 列现在可能为空（无 LLM 回复），render_profile_html_multi 容忍空列
（cases=None → "待回填"）。
"""
import io, json, os, pickle, sys
sys.path.insert(0, "src")
from nhx import capability_profile, knowledge

ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
gold = pickle.load(open(os.path.join(ROOT, "盲法对照实验", "benchmark_v2",
                                     "_gold_results93v2.pkl"), "rb"))
gold_map = {c: set(gold["results"][c]["gold_members"]) for c in gold["case_ids"]}
skill_md = os.path.join(ROOT, "doubao-acupuncture-diagnosis", "SKILL.md")
pool = knowledge.import_skill_markdown(skill_md)

def _prof(runs_dir):
    if not os.path.isdir(runs_dir) or not any(f.endswith(".json") for f in os.listdir(runs_dir)):
        return None
    return capability_profile.capability_profile(
        runs_dir, gold_map, repo_root=ROOT, pool=pool, tau=0.9, top_n=10)

profiles = []
labels = []
runs_v202 = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_2_baseline_bundle", "runs")
runs_v205 = os.path.join(ROOT, "_blind_bundle_out", "blind_v20_5_bundle", "runs")
runs_agnies = os.path.join(ROOT, "runs", "_agnies_v20_5_semantic")

p = _prof(runs_v202)
if p:
    profiles.append(p); labels.append("v20.2基线")
p = _prof(runs_v205)
if p:
    profiles.append(p); labels.append("v20.5启发式")
p = _prof(runs_agnies)
if p:
    profiles.append(p); labels.append("agnes-v20.5语义")
else:
    # 占位列（待 LLM 回填）
    profiles.append({"f1_mean": None, "exact_rate": None, "cases": None,
                      "group_hit": {"strict_hits": 0, "tau_hits": 0,
                                     "best_jac_mean": None},
                      "per_case_gh": {}, "blind_total": None, "blind_count": None,
                      "gap_top": [], "scorer": "待 LLM 回填（--offline 拿 prompt 包后 "
                                                "运行 AGNES_API_KEY + --api）",
                      "tau": 0.9})
    labels.append("agnes-v20.5语义（待回填）")

out = os.path.join(ROOT, "nhx-engine", "data", "normalized",
                   "capability_profile_3col.html")
capability_profile.render_profile_html_multi(profiles, labels, out)
print("三列能力画像 -> %s" % out)
print("列:", labels)
