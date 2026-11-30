---
name: ocean-threshold-events
description: 判定海洋 NetCDF 中的高值、低值和持续超限事件，统计超限面积、占比与频次，并核对海洋热浪、冷事件等有正式名称的判据。
---

# 海洋超阈值事件分析

1. 从本轮和历史记录确认文件、变量或派生指标、时段、区域、深度及阈值口径。新数据或口径不明时用 `analyze_ocean_grid(mode="inspect")` 检查变量、单位、时间坐标和层位，再补问会改变判定的条件。本轮文件用 `files`，历史文件用 `input_ref_ids`。区域和层位都未指定时用文件覆盖范围及最浅层，并报告实际范围。合成流速和推算声速先加载 `ocean-spatiotemporal` 的 `currents` 或 `sound_speed` 专题。
2. 调用 `analyze_ocean_grid(mode="threshold")`。在 `threshold` 中填写 `operator` 和 `value`，或用 `percentile` 取代 `value`。按用户原意保留 `>`、`>=`、`<`、`<=`，例如“超过”用 `>`，“至少”用 `>=`。百分位以选区内全部有效格点×时次按格点面积加权。报告算出的阈值和比较符，并说明并列值对实际超限比例的影响。有单位时核对并换算到文件单位。文件单位缺失时，明确按原始数值比较可省略 `units`，只有用户确认物理单位后才传 `units_confirmed=true`。
3. 默认以区域面积加权均值判定事件。`point=[经度,纬度]` 使用最近格点，报告实际坐标。范围事件使用 `area_gate`，例如 `{ "metric": "fraction", "operator": ">=", "value": 0.2 }` 判定至少 20% 的有效面积超限。`metric="area_km2"` 用平方千米。两种范围门槛都先按变量阈值逐格判定。区域均值和范围事件可传 `min_region_coverage`，覆盖率分母为选区全部格点面积，包含陆地及缺测。覆盖率门槛只影响事件判定，原空间统计仍保留。
4. 连续事件默认至少 1 个超限采样，用户给出更长要求时传 `min_samples`。确认日采样后，“连续 3 个日样本”用 `min_samples=3`。要求实测持续时间时用 `min_duration_hours`，它需要完整且连续的文件时间边界。两项同时给出时都须满足。提供已知的 `cadence_hours`；工具可从至少三个等间隔时点推断采样间隔。低覆盖、缺测、条件未达、刻意跳过的日期和间隔不符均切段。起止碰到分析窗口时，说明记录边界以窗口为限。
5. 以 `event_status` 回答发生、未发生或证据不足。`event_exceeds` 表示单次命中，`event_number` 标在合格段的最后一行。报告事件的目标、门槛、起止、峰值和采样数，有文件时间边界时附时长。按 `event_evidence_gaps` 交代可能漏判的原因。`exceed_fraction` 的分母是该时次有效观测面积。频次图的分母是每格自身的有效观测次数。可同时存在局部超限和区域均值全程未越线。默认交付频次 PNG 和 CSV。

遇到海洋热浪、冷事件、低氧或复合胁迫等名称，先调用 `load_analysis_skill(name="ocean-threshold-events", topic="event_definitions")` 查阅[事件定义](references/event_definitions.md)，核对名称所需的基线、窗口和变量。样本内百分位结果以“选定样本内超限”描述。
