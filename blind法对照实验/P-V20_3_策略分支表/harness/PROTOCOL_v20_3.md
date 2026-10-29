# v20.3 盲法重跑协议（策略分支条件表验证）

> 目的：对 SKILL.md v20.3（新增「★ 策略分支条件表」12 条教程明文判据）做**外部洁净盲法**测量。
> 执行者＝**omp 外部 LLM（`--no-session` 新会话）**；本仓库只做评分与登记。

---

## 0. 与 v19 harness 的关系

同构于 `P-C_受控实验/C7_多指麻分经/blind_v19_harness/`（Path A 外部执行者模式），差异：
- 技能副本＝**v20.3 现行目录**（含 v20.3 条文），非 v19 冻结；
- prompt 新增「分支选择」输出字段（记录执行者是否按分支条件表选路径，供事后核查执行率，**不参与 F1 计算**）；
- 评分器参照基线更新：`v19盲法 437/181/256 / 0.6104`（外部盲法级）与 `v19预测级 424/265/269 / 0.5991`。

## 1. §33 合规说明（为什么这次盲法合法）

- **写规则的人**：SKILL.md v20.3 的 12 条分支判据**全部出自教程原文行号**（L2149/L1079/L2370/L2070/L1687/L775/L712/L2000/L2401/L1832/L2347/L1093/L842/L801/L840/L1784/L1802/L1727/L2216/L2389/L2334/L503/L1783），**未使用 86 案 gold 任何统计量**。
- **跑盲法的人**：omp 外部 LLM，`--no-session` 新进程，cwd 限定在 bundle 目录，物理上**读不到**仓库 gold / 历史预测。
- 两个角色分离 ⇒ 不触发 §33 的"同批调参后重测"禁令；P-N-C 泄漏教训（as-run 0.6741→strict 0.6676）已通过"执行者不读 gold"消除。

## 2. 构建与交付

```powershell
python "blind法对照实验\P-V20_3_策略分支表\harness\build_harness.py"
# → D:\AI\DSH\workaero\nhx-acupuncture-diagnosis\_blind_bundle_out\blind_v20_3_bundle\（+ 同名 zip）
```

bundle 自检（构建脚本已内置 assert）：
1. `skill/doubao-acupuncture-diagnosis/SKILL.md` 含 `v20.3` 与 `策略分支条件表`；
2. `cases/` 86 案仅含症状字段，无 gold、无处方、无历史预测；
3. `manifest.sha256` 覆盖全部输入件。

## 3. 执行（omp 外部 LLM）

- 模型：`omp -p --model gpt-5.1-codex --no-session`（与 v19 盲法执行者 DeepSeek V4.1 不同族，独立性更强；272K ctx 足够 86 案逐案独立调用，每案只读 SKILL.md + 按需 references，不整读教程_utf8.txt——教程依据已内联进 v20.3 分支表条文）。
- 每案：cwd=bundle 目录，把 `prompts/<shard>_<n>_<case>.txt` 整文件作为 `-p` 输入，stdout 存 `runs/<case>.json`。
- 片内严格按 `run_plan.json` 序号执行（R-FU 上游＝执行者自己先前案输出）；跨片不共享上游。
- 输出解析：剥掉可能的 ```json 围栏后 `json.loads`；失败重试 1 次（同 prompt，不改写）；再失败记 SKIPPED。

## 4. 评分（本仓库）

```powershell
python "blind法对照实验\P-V20_3_策略分支表\harness\score_blind_runs.py" --runs <runs目录> --out blind_v20_3_score.txt
```

闸门与口径同 v19：86/86 完整性、canonical_scorer 唯一口径、泄漏探测（对 v14r5 as-run >50% 告警 + gold 全同 >20% 复核）、链内/单诊分层、分支选择字段执行率统计（仅登记，不计 F1）。

## 5. 结论口径（提前锁死）

| 允许 | 禁止 |
|---|---|
| "v20.3 盲法：TP/FP/FN / F1 = a/b/c/d（omp gpt-5.1-codex 外部执行）"，与 v19 盲法 0.6104 并列给 ΔF1 | 把盲法级数字表述为临床复现率 |
| 若单诊层 F1 上升 ⇒ 登记"策略分支条件表验证通过，v20.3 转正" | 若不上升，**不得**反向改表再重测同一批（§33） |
| 副作用案（v19 盲法 F1>0.8 而 v20.3 下降）逐案列出 | 事后调 prompt / 技能再跑同一批 |
