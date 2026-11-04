"""agnes-v20.5 语义重跑落地包：prompt 包已生成（86 份）。

本工具说明 + ingest 钩子：
- LLM（agnes-3.0-flash 或等价）逐案回复后，把 <case>.json 放进
  runs/_agnies_v20_5_pkg/predictions/，再 `python tools/run_agnies_v205.py --ingest`
  会整理成 runs/_agnies_v20_5_semantic/<case>.json；
- 之后 `nhx workbench --runs runs/_agnies_v20_5_semantic --label "agnes-v20.5语义" ...`
  可加第三列。

当前状态（无 API key）：prompt 包就绪，**尚无 LLM 回复** → 第三列待回填。
"""
import io, os

ROOT = r"D:\AI\DSH\workaero\nhx-acupuncture-diagnosis"
pkg = os.path.join(ROOT, "runs", "_agnies_v20_5_pkg")
prompts = sorted(f for f in os.listdir(pkg) if f.endswith(".prompt.md")) if os.path.isdir(pkg) else []
pred = os.path.join(pkg, "predictions")
n_pred = len([f for f in os.listdir(pred) if f.endswith(".json")]) if os.path.isdir(pred) else 0
print("agnies-v20.5 prompt 包: %d 份" % len(prompts))
print("已回填 LLM 回复: %d / %d" % (n_pred, len(prompts)))
print("状态:", "待 LLM 回填" if n_pred < len(prompts) else "可 --ingest")
