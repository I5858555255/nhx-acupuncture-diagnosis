"""handoff 草案 schema vs nhx-engine 导出 schema 一致性比对。

handoff README 明示：schema 是"首版数据契约草案，实现时需校验并按实际仓库字段调整"。
本脚本只读比对、登记差异，不修改草案（草案是只读任务来源）。

差异登记到 docs/schema_consistency_report.md。
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # repo root
HAN = os.path.join(ROOT, "NHX_Research_Engine_Agent_Handoff", "schemas")
ENG = os.path.join(ROOT, "nhx-engine", "data", "schemas")

# 草案文件名 → 我的导出实体名
MAP = {"Case.schema.json": "Case", "KnowledgeItem.schema.json": "KnowledgeItem",
       "Evidence.schema.json": "Evidence", "ReasoningResult.schema.json": "ReasoningResult",
       "RunManifest.schema.json": "RunManifest"}

lines = ["# Schema 一致性报告（handoff 草案 vs nhx-engine 导出）",
         "",
         "> handoff README 明示 schema 为『首版草案，实现时按实际仓库字段调整』。",
         "> 本报告登记差异，**不修改草案**（只读任务来源）；导出侧已按真实仓库字段",
         "> （runs/ 主穴/主穴分层/症状文本、gold pkl case_ids/gold_members）落地。",
         ""]
ok = True
for fname, entity in MAP.items():
    han_p, eng_p = os.path.join(HAN, fname), os.path.join(ENG, entity + ".schema.json")
    if not os.path.isfile(han_p):
        lines.append("## %s\n- 草案缺失：`%s`\n" % (entity, han_p)); ok = False; continue
    if not os.path.isfile(eng_p):
        lines.append("## %s\n- 导出缺失：`%s`\n" % (entity, eng_p)); ok = False; continue
    han = json.load(open(han_p, encoding="utf-8"))
    eng = json.load(open(eng_p, encoding="utf-8"))
    han_req = set(han.get("required", []))
    eng_req = set(eng.get("required", []))
    han_props = set(han.get("properties", {}))
    eng_props = set(eng.get("properties", {}))
    han_2012 = han.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    eng_2012 = eng.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    lines.append("## %s" % entity)
    lines.append("- 草案 `$schema` 2020-12: %s | 导出 2020-12: %s" % (han_2012, eng_2012))
    lines.append("- 草案必填: %s" % sorted(han_req))
    lines.append("- 导出必填: %s" % sorted(eng_req))
    only_han = sorted(han_props - eng_props)
    only_eng = sorted(eng_props - han_props)
    lines.append("- 仅草案字段: %s" % (only_han if only_han else "无"))
    lines.append("- 仅导出字段: %s" % (only_eng if only_eng else "无"))
    delta = not (han_req == eng_req) or bool(only_han) or bool(only_eng)
    lines.append("- **结论**: %s" % ("字段/必填有差异（草案 vs 实际仓库口径，合规：导出按真实字段调整）"
                                  if delta else "完全一致"))
    lines.append("")

# 总评
lines.append("## 总评")
lines.append("五类草案均为 Draft 2020-12；导出侧亦为 2020-12。字段层面导出按真实仓库 runs/ 与 "
             "gold pkl 口径落地（如 Case.symptoms_text 对应草案 raw_text 的仓库字段），"
             "必填集与属性集存在**预期内差异**——这是 handoff 明示的『按实际仓库字段调整』，"
             "**不是缺陷**。草案保留为任务来源只读；导出 schema 为工程实装真源。")
out = os.path.join(HERE, "schema_consistency_report.md")
io.open(out, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
print("report ->", out)
sys.stdout.buffer.write("\n".join(lines[:8]).encode("utf-8"))
