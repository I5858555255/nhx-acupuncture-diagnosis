# PREREG_WP5_终测（BDRT locked-test 一次性）

> 提交时间：2026-12-07（locked 集结果产生前）
> 执行档：omp 19.2.1 + agnes-3.0-flash（同档，N6）

## 冻结配置（WP4 结果出来后选定，至多 1 个候选臂 + Arm-0）
- 候选臂选择规则（预锁）：WP4 验收门（BDRT-dev 不降 + L5>MDE + 分层无超 MDE 退步 +
  越界/幻觉不升 + 同档）全部通过的臂中，L5 最高的 1 个；全不过 → 只跑 Arm-0。
- 每配置在 BDRT **locked-test**（`cases.jsonl` 中 split=locked，SHA-256 已固化于
  `P-Q2_BDRT/stats.json`，本 PREREG 之后只评一次，N4）上各评一次。

## 规模
- locked 集按 A/B/C 类同 WP2 比例抽样：A ≤150、B ≤40、C ≤20（实际取 locked 子集，
  不足即全取；总量 ≤210 单元/配置 × 配置数（≤2））
- K=1（终测单次评估；L3 稳定性由 WP1d K=5 噪声带提供，不重跑）

## 指标
- L1 REF-recall / L1b 出处覆盖·幻觉率 / L2 契约合规（9 环节字段齐全率，机械判）
  / L4 三维一致率（若 κ 仍 FAIL 则 NOT_RUN）/ L5 达成率（86 案 F1 ÷ 0.5715 中档 ceiling）
- 结论三选一：建议合入 / 建议放弃 / 需补证（HARD-05：不自动合入）

## N2 lint
- locked 集 SHA 与 WP2 固化值一致方可执行（执行脚本断言）；prompt 不含 gold/案号/症状 5-gram

## 预算
- ≤ 420 次调用（2 配置 × 210）；时延 ≈ 6–8 h；成本 20 元量级；随用户全权指示申报
