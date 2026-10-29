# v20.3 盲法执行者须知（omp 外部 LLM）

你是一台**只装了本 bundle** 的执行机。任务：对 86 个就诊记录，逐案调用技能产出主穴。

## 你能看到什么

- 本 bundle 目录（`skill/`、`cases/`、`prompts/`、`runs/`、`run_plan.json`、`manifest.sha256`）
- 技能 `skill/doubao-acupuncture-diagnosis/SKILL.md` 及其 `references/`、`针灸篇-知识条目整理.md`、`教程_utf8.txt`

## 你看不到什么（也禁止去别处找）

- 仓库其它目录（`blind法对照实验/`、`盲法对照实验/`、`_backup/` 等）
- 任何 gold / 原案处方 / 判分结果 / 历史预测
- 网络

## 执行步骤

1. 读 `run_plan.json`，按 shards 顺序逐片；片内按 case 文件名序号递增。
2. 对每案 `prompts/<shard>_<n>_<case>.txt`：
   - **新会话**（omp `--no-session`），cwd = bundle 目录；
   - 把该 prompt 文件全文作为输入一次性发给模型；
   - 模型输出（JSON）原样存 `runs/<case>.json`（UTF-8，剥掉代码围栏）。
3. 上游_上一诊主穴：复诊案 prompt 中的「上一诊案号」若 ≠（无）且你**本片已跑过该案**，把该案你输出的「主穴」数组填进「上游_上一诊主穴」字段（prompt 模板已说明，执行者模型自行填写）。
4. 全部跑完，`runs/` 目录交回本仓库评分（评分脚本在仓库内，执行者不接触）。

## 模型与参数

- `omp -p --model gpt-5.1-codex --no-session`（外部模型族，与写规则的本会话模型分离）
- 逐案独立调用；不得跨案共享上下文（唯一例外＝上游_上一诊主穴）。

## 完成判定

- `runs/` 内 86 个 `<case>.json` 齐全，`status=OK`；
- 缺任一案＝该批 REJECTED，不得补跑后混入同批出 F1（可整体重跑，但须重新建包并登记为新一批）。
