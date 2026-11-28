# 模块与边界验证

所属领域 AI/ML，子方向 传统ML。

## 功能模块

| 序号 | 模块 | 职责 | 实现 | 测试 |
| --- | --- | --- | --- | --- |
| M1 | station_snapshots | 单据接入与时点裁决 | `src/rainrelay/station_snapshots/service.py` | `tests/test_station_snapshots.py` |
| M2 | hydraulic_signals | 业务特征与时点档案 | `src/rainrelay/hydraulic_signals/service.py` | `tests/test_hydraulic_signals.py` |
| M3 | pump_subspace | 训练、估计与基线 | `src/rainrelay/pump_subspace/service.py` | `tests/test_pump_subspace.py` |
| M4 | relay_backtest | 时间回放与核验 | `src/rainrelay/relay_backtest/service.py` | `tests/test_relay_backtest.py` |
| M5 | rain_regimes | 群组偏移与可信分派 | `src/rainrelay/rain_regimes/service.py` | `tests/test_rain_regimes.py` |
| M6 | spare_relay | 业务锁与资源分派 | `src/rainrelay/spare_relay/service.py` | `tests/test_spare_relay.py` |
| M7 | dispatch_calendar | 逐单证据与资源守恒 | `src/rainrelay/dispatch_calendar/service.py` | `tests/test_dispatch_calendar.py` |
| M8 | station_issuance | 版本登记与追溯 | `src/rainrelay/station_issuance/service.py` | `tests/test_station_issuance.py` |

## 易错边界

| 用例 | 业务后果 | 处理位置 | 验证位置 |
| --- | --- | --- | --- |
| TRAP-14 | 同版本异值隔离，较旧修订不能复活 | `src/rainrelay/station_snapshots/service.py` | `tests/test_station_snapshots.py::test_conflicting_revision_is_quarantined` |
| TRAP-19 | 业务锁优先，未获准的单据不消耗资源 | `src/rainrelay/spare_relay/service.py` | `tests/test_spare_relay.py::test_prohibited_entries_never_spend` |
| TRAP-26 | 使用过期版本登记被拒，保留前次结果 | `src/rainrelay/station_issuance/service.py` | `tests/test_station_issuance.py::test_stale_generation_keeps_prior` |
| TRAP-32 | 零方差业务特征仍有有界尺度 | `src/rainrelay/hydraulic_signals/service.py` | `tests/test_hydraulic_signals.py::test_zero_variance_uses_unit_scale` |
| TRAP-42 | 训练冻结后到达的单据或回执不会回填 | `src/rainrelay/hydraulic_signals/service.py` | `tests/test_hydraulic_signals.py::test_future_and_late_measurements_do_not_fit` |
| TRAP-43 | 训练与独立回放的单据按时段隔离 | `src/rainrelay/relay_backtest/service.py` | `tests/test_relay_backtest.py::test_holdout_separates_ordered_periods` |
| TRAP-44 | 稀疏或常量参考出现越界值时拦住自动分派 | `src/rainrelay/rain_regimes/service.py` | `tests/test_rain_regimes.py::test_constant_distribution_detects_outside` |
| TRAP-53 | 同批重排仍得到相同证据和决策 | `src/rainrelay/dispatch_calendar/service.py` | `tests/test_dispatch_calendar.py::test_report_is_permutation_invariant` |
| TRAP-54 | 单笔推理与合并调用的结果一致 | `src/rainrelay/pump_subspace/service.py` | `tests/test_pump_subspace.py::test_score_is_batch_invariant` |
| TRAP-61 | 迟到修订不改回放评分与结论 | `src/rainrelay/relay_backtest/service.py` | `tests/test_relay_backtest.py::test_late_revision_does_not_change_replay` |
| TRAP-62 | 矛盾最高修订退出排序且不计未结案 | `src/rainrelay/relay_backtest/service.py` | `tests/test_relay_backtest.py::test_conflicting_top_revision_exits_ranking` |
| TRAP-63 | 未结案单可能翻转排序结论时回放标待核，拨配沿用人工复核 | `src/rainrelay/relay_backtest/service.py` | `tests/test_relay_backtest.py::test_unclosed_orders_can_leave_replay_pending` |
