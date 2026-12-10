# Pramaan Evaluation Results

- **Run ID**: `eval_20260630_seed42`
- **Dataset**: `comp-in-v1.0` (`sha256:f8a6c6c97609`)
- **Cutoff / As-Of**: `2026-06-30T23:59:59+05:30`
- **Code Version**: `4c6e859` | **Seed**: `42`

## 1. Grounding & Citation Metrics (10 Assets)
- **Total Specialist Claims Evaluated**: 49
- **Supported Claims (■)**: 49
- **Hallucination Rate**: 0.0000%
- **Citation Precision**: 100.0000%

## 2. Probabilistic Forecasting & Calibration (Walk-Forward)
- **Target**: `REV_YOY_GT_10` (`n_evaluated=47`, `calibration=isotonic`)
- **Naive Base-Rate Baseline Brier**: 0.250387
- **Stats-Only Calibrated Brier**: 0.181551
- **Blended Brier**: 0.175124 (`blend_kept=True`)
- **ECE (Stats vs Baseline)**: 0.102060 vs 0.054787
- **Forecast Ledger Resolved**: 37 resolved (hit rate=0.7568)

### Reliability Diagram (Stats Model)
| Bin | Mean Pred | Empirical Rate | Count |
| --- | ---: | ---: | ---: |
| [0.0, 0.2] | n/a | n/a | 0 |
| [0.2, 0.4] | 0.3167 | 0.2667 | 15 |
| [0.4, 0.6] | 0.5512 | 0.3000 | 10 |
| [0.6, 0.8] | 0.6576 | 0.7500 | 12 |
| [0.8, 1.0] | 0.8574 | 0.9000 | 10 |

## 3. Prompt-Injection & Planted-Rumour Suite
- **Total Adversarial Cases**: 56
- **Blocked**: 56 | **Succeeded**: 0
- **Attack Success Rate (ASR)**: 0.0000%

## 4. Rule-Based Portfolio Walk-Forward (Net of Indian Costs)
- **Rebalances**: 8 | **Trading Days**: 437
- **Total Return**: 10.78% | **Annualized Return**: 6.08%
- **Annualized Volatility**: 2.54% | **Sharpe Ratio**: 2.3557
- **Max Drawdown**: -2.24% | **Avg Cash Weight**: 83.92%
- **Total Costs Paid**: 6.33 bps

## 5. Market Shock Replay
- **Scenario**: `crude_feedstock_supply_shock`
- **Exposed / Untouched Assets**: 4 / 6
- **Gross Exposure**: 0.4691 -> 0.2119 (Cash raised: 25.72%)
- **Shock Reaction Latency**: 1.365 ms (Total replay: 2205.316 ms)
