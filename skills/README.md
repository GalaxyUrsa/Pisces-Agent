# Pisces-Agent 技能目录

从研究问题找到本地执行入口或 OceanMind 方法原文。「已接入」可以按规程执行，「已验证」的适用范围见具体算例，「仅参考」可用于了解方法。

OceanMind 固定版本 `21517d0f8ab1e93b621308c17a847dd6885f9f70`。

## 时空与垂向

| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |
| --- | --- | --- | --- | --- |
| [时空分布与区域差异](ocean-spatiotemporal/SKILL.md) · Pisces · `ocean-spatiotemporal` | 已验证 | 两区均值相差多少，变量随时空如何变化 | 带坐标的 NetCDF 网格 | 时序、地图和原表 |
| [两期变化、剖面与断面](ocean-spatiotemporal/references/change_section.md) · Pisces · `change_section` | 已接入 | 两期或两层之间有哪些差异 | 可对齐的时次、层位与网格 | 两组原图、差值及数值表 |
| [数据集概况](oceanmind-ant/ocean-dataset-info/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_dataset_info/SKILL.md) · `ocean_dataset_info` | 仅参考 | 有哪些变量、层位和时次 | 数据配置与文件元信息 | 覆盖范围与变量清单 |
| [派生量霍夫默勒图](oceanmind-ant/ocean-derived-hovmoller-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_hovmoller_analysis/SKILL.md) · `ocean_derived_hovmoller_analysis` | 仅参考 | 流速等诊断量如何传播 | 派生场及时间和空间坐标 | 时深或时空图 |
| [派生量剖面](oceanmind-ant/ocean-derived-profile-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_profile_analysis/SKILL.md) · `ocean_derived_profile_analysis` | 仅参考 | 诊断量如何随深度变化 | 多层原始变量与诊断定义 | 诊断量垂向曲线 |
| [派生量空间分布](oceanmind-ant/ocean-derived-spatial-field-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_spatial_field_analysis/SKILL.md) · `ocean_derived_spatial_field_analysis` | 仅参考 | 选定层位上诊断量如何分布 | 诊断所需变量与层位 | 二维诊断场 |
| [派生量时序](oceanmind-ant/ocean-derived-timeseries-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_timeseries_analysis/SKILL.md) · `ocean_derived_timeseries_analysis` | 仅参考 | 派生量随时间如何变化 | 原始要素序列及派生公式 | 诊断量时间序列 |
| [原始场可视化](oceanmind-ant/ocean-field-visualization/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_field_visualization/SKILL.md) · `ocean_field_visualization` | 仅参考 | 如何查看选定变量 | 含地理坐标的变量 | 可视化场 |
| [霍夫默勒图](oceanmind-ant/ocean-hovmoller-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_hovmoller_analysis/SKILL.md) · `ocean_hovmoller_analysis` | 仅参考 | 信号如何沿选定轴随时间传播 | 含时间与剖面坐标的场 | 时空剖面图 |
| [分层平均](oceanmind-ant/ocean-layer-mean-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_layer_mean_analysis/SKILL.md) · `ocean_layer_mean_analysis` | 仅参考 | 两个层界之间的平均值是多少 | 垂向变量与固定或动态层界 | 层平均场 |
| [海域掩膜](oceanmind-ant/ocean-masking-workflow/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_masking_workflow/SKILL.md) · `ocean_masking_workflow` | 仅参考 | 如何限定多边形或等深线内的分析域 | 网格、区域顶点或水深 | 有效区域掩膜 |
| [混合层平均](oceanmind-ant/ocean-mixed-layer-mean-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_mixed_layer_mean_analysis/SKILL.md) · `ocean_mixed_layer_mean_analysis` | 仅参考 | 混合层内的平均值是多少 | 垂向场与动态混合层深度 | 混合层平均场 |
| [海洋场预处理](oceanmind-ant/ocean-preprocessing/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_preprocessing/SKILL.md) · `ocean_preprocessing` | 仅参考 | 如何为后续分析准备可比数据 | 原始场和处理要求 | 经处理的分析场 |
| [垂向剖面](oceanmind-ant/ocean-profile-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_profile_analysis/SKILL.md) · `ocean_profile_analysis` | 仅参考 | 指定位置或海区如何随深度变化 | 多层场及位置 | 剖面曲线 |
| [沿线断面](oceanmind-ant/ocean-section-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_section_analysis/SKILL.md) · `ocean_section_analysis` | 仅参考 | 沿指定路径的垂向结构怎样 | 三维场与断面顶点 | 沿程垂向断面 |
| [原始量空间分布](oceanmind-ant/ocean-spatial-field-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_spatial_field_analysis/SKILL.md) · `ocean_spatial_field_analysis` | 仅参考 | 某层某时变量在哪里偏高 | 变量场、层位及时次 | 二维空间场 |
| [海区时间变化](oceanmind-ant/ocean-timeseries/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_timeseries/SKILL.md) · `ocean_timeseries` | 仅参考 | 一个海区或点位如何随时间变化 | 带空间坐标的时间序列场 | 时序图与统计 |
| [时间序列提取](oceanmind-ant/ocean-timeseries-extraction/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_timeseries_extraction/SKILL.md) · `ocean_timeseries_extraction` | 仅参考 | 如何从四维场提取一条时间序列 | 选定范围的四维数据 | 时间序列 |
| [垂向积分](oceanmind-ant/ocean-vertical-integral/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_vertical_integral/SKILL.md) · `ocean_vertical_integral` | 仅参考 | 指定深度范围内的积分量是多少 | 垂向场与层厚 | 垂向积分场 |
| [水柱结构诊断](oceanmind-ant/ocean-vertical-structure/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_vertical_structure/SKILL.md) · `ocean_vertical_structure` | 仅参考 | 混合层和跃层分别有多深 | 多层温度或密度 | 特征层深度 |

- **时空分布与区域差异** · `load_analysis_skill(name='ocean-spatiotemporal')`
  - 双区均值按纬带面积加权，缺测格不计入有效面积，核对 A−B。 复跑命令为 `python -m unittest backend.tests.test_ocean_analysis.OceanAnalysisTests.test_weighted_difference_and_missing_cells_in_sandbox`。
- **两期变化、剖面与断面** · `load_analysis_skill(name='ocean-spatiotemporal', topic='change_section')`

## 气候态与变化

| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |
| --- | --- | --- | --- | --- |
| [气候态与距平](ocean-spatiotemporal/references/climatology_anomaly.md) · Pisces · `climatology_anomaly` | 已接入 | 某月比同期多年基准高多少 | 目标与基准期的同变量序列 | 气候态、目标值和距平 |
| [距平分析](oceanmind-ant/ocean-anomaly-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_anomaly_analysis/SKILL.md) · `ocean_anomaly_analysis` | 仅参考 | 目标期偏离同期均值多少 | 目标场与基准期序列 | 带符号距平场 |
| [气候态分析](oceanmind-ant/ocean-climatology-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_climatology_analysis/SKILL.md) · `ocean_climatology_analysis` | 仅参考 | 平均季节循环是什么样 | 跨年份的同变量采样 | 分月或分季基准场 |
| [时间重采样](oceanmind-ant/ocean-timeseries-resampling/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_timeseries_resampling/SKILL.md) · `ocean_timeseries_resampling` | 仅参考 | 如何得到较粗时间尺度的区域均值 | 区域序列与原始采样间隔 | 重采样序列 |
| [线性趋势](oceanmind-ant/ocean-trend-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_trend_analysis/SKILL.md) · `ocean_trend_analysis` | 仅参考 | 所选时期内的长期变化率是多少 | 变量序列与时间坐标 | 趋势斜率 |

- **气候态与距平** · `load_analysis_skill(name='ocean-spatiotemporal', topic='climatology_anomaly')`
  - 适配 `ocean_climatology_analysis` 的范围为分月同期参考均值。
  - 适配 `ocean_anomaly_analysis` 的范围为同口径目标相对同期基准的距平。

## 事件检测

| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |
| --- | --- | --- | --- | --- |
| [连续超阈值事件](ocean-threshold-events/SKILL.md) · Pisces · `ocean-threshold-events` | 已验证 | 是否连续超限，受影响面积多少 | 带单位的网格时序、阈值与持续期 | 判定、面积、频次图及原表 |
| [正式事件判据核对](ocean-threshold-events/references/event_definitions.md) · Pisces · `event_definitions` | 已接入 | 现有证据是否满足具名事件的定义 | 事件定义、基准期与观测条件 | 所需判据与缺口 |
| [藻华检测](oceanmind-ant/ocean-bloom-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_bloom_detection/SKILL.md) · `ocean_bloom_detection` | 仅参考 | 叶绿素高值持续了多久 | 叶绿素序列与持续判据 | 藻华时段与分布 |
| [涡旋检测](oceanmind-ant/ocean-eddy-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_eddy_detection/SKILL.md) · `ocean_eddy_detection` | 仅参考 | 某时次哪里存在涡旋 | 水平速度场及坐标 | 涡旋位置与属性 |
| [涡旋追踪](oceanmind-ant/ocean-eddy-tracking/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_eddy_tracking/SKILL.md) · `ocean_eddy_tracking` | 仅参考 | 同一个涡旋如何随时间移动 | 连续时次的 u/v 流速场与检测参数 | 最近邻关联的涡旋轨迹与轨迹统计 |
| [富营养化迹象检测](oceanmind-ant/ocean-eutrophication-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_eutrophication_detection/SKILL.md) · `ocean_eutrophication_detection` | 仅参考 | 异常叶绿素是否持续升高 | 叶绿素距平、可选溶解氧 | 持续异常事件 |
| [两期事件比较](oceanmind-ant/ocean-event-comparison/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_event_comparison/SKILL.md) · `ocean_event_comparison` | 仅参考 | 两期事件发生情况如何不同 | 相同判据下的两期事件 | 两期对比及差值 |
| [事件计数时序](oceanmind-ant/ocean-event-count-timeseries/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_event_count_timeseries/SKILL.md) · `ocean_event_count_timeseries` | 仅参考 | 各时段发生多少事件 | 带时间的事件记录 | 事件计数序列 |
| [事件频率分布](oceanmind-ant/ocean-event-frequency-map/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_event_frequency_map/SKILL.md) · `ocean_event_frequency_map` | 仅参考 | 哪些区域反复发生事件 | 逐时事件掩膜与有效观测 | 频率图与热点 |
| [事件统计](oceanmind-ant/ocean-event-statistics/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_event_statistics/SKILL.md) · `ocean_event_statistics` | 仅参考 | 事件持续期和规模如何分布 | 有边界的事件记录 | 事件统计摘要 |
| [海洋锋面检测](oceanmind-ant/ocean-front-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_front_detection/SKILL.md) · `ocean_front_detection` | 仅参考 | 温盐梯度锋位于何处 | 温度或盐度及地理坐标 | 锋面位置图 |
| [海洋热浪识别](oceanmind-ant/ocean-heatwave-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_heatwave_detection/SKILL.md) · `ocean_heatwave_detection` | 仅参考 | 按所选参考期和持续条件，哪些时段出现海洋热浪 | 温度时序、百分位阈值、持续期与基准口径 | 热浪日数与累积负荷 |
| [低氧事件检测](oceanmind-ant/ocean-hypoxia-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_hypoxia_detection/SKILL.md) · `ocean_hypoxia_detection` | 仅参考 | 何时何处出现低氧 | 氧浓度、单位和低氧判据 | 低氧事件与分布 |
| [急流检测](oceanmind-ant/ocean-jet-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_jet_detection/SKILL.md) · `ocean_jet_detection` | 仅参考 | 高速流核分布在哪里 | 东西和南北速度 | 流核位置 |
| [流轴弯曲检测](oceanmind-ant/ocean-meander-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_meander_detection/SKILL.md) · `ocean_meander_detection` | 仅参考 | 哪些位置存在高曲率流路 | 水平速度分量 | 弯曲流段 |
| [上升流事件检测](oceanmind-ant/ocean-upwelling-detection/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_upwelling_detection/SKILL.md) · `ocean_upwelling_detection` | 仅参考 | 持续冷异常是否伴随上升流迹象 | 温度距平及检测判据 | 上升流候选事件与分布 |
| [水团与事件关联](oceanmind-ant/ocean-watermass-event-association/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_watermass_event_association/SKILL.md) · `ocean_watermass_event_association` | 仅参考 | 事件热点与哪些水团重合 | 事件位置与水团分类 | 水团内事件分布 |

- **连续超阈值事件** · `load_analysis_skill(name='ocean-threshold-events')`
  - 用合成流速和声速验证范围与区域均值事件，并复核报告引用。 复跑命令为 `python -m unittest backend.tests.test_ocean_skill.OceanSkillTests.test_threshold_skill_delivers_derived_events_and_report_evidence`。
- **正式事件判据核对** · `load_analysis_skill(name='ocean-threshold-events', topic='event_definitions')`

## 动力与输运

| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |
| --- | --- | --- | --- | --- |
| [海流分量与合成流速](ocean-spatiotemporal/references/currents.md) · Pisces · `currents` | 已验证 | 流速和流向如何从分量计算 | 同网格东西与南北速度 | 速度、流向与覆盖率 |
| [温盐推算声速](ocean-spatiotemporal/references/sound_speed.md) · Pisces · `sound_speed` | 已验证 | 温盐条件对应的海水声速是多少 | 物理类型与单位明确的温盐、压力和位置 | TEOS-10 声速 |
| [跨断面体积输运](ocean-spatiotemporal/references/transect_transport.md) · Pisces · `transect_transport` | 已接入 | 有多少海水穿过指定断面 | 速度分量、顶点、层厚和湿格 | 带符号的输运时序与断面图 |
| [示踪物收支](oceanmind-ant/ocean-budget-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_budget_analysis/SKILL.md) · `ocean_budget_analysis` | 仅参考 | 哪些过程改变示踪物含量 | 示踪物、流速与网格尺度 | 各过程收支项 |
| [派生场计算](oceanmind-ant/ocean-derived-field-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_field_analysis/SKILL.md) · `ocean_derived_field_analysis` | 仅参考 | 从基础要素能得到哪些诊断量 | 原始变量与计算定义 | 诊断量场 |
| [海洋动力诊断](oceanmind-ant/ocean-dynamics-diagnostics/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_dynamics_diagnostics/SKILL.md) · `ocean_dynamics_diagnostics` | 仅参考 | 流场中有哪些剪切或辐散结构 | 速度分量与网格尺度 | 涡度、应变等动力场 |
| [水平平流贡献](oceanmind-ant/ocean-horizontal-advection-attribution/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_horizontal_advection_attribution/SKILL.md) · `ocean_horizontal_advection_attribution` | 仅参考 | 平流可解释多少示踪物变化 | 速度、示踪物及水平梯度 | 水平平流倾向项 |
| [区域总储量](oceanmind-ant/ocean-inventory-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_inventory_analysis/SKILL.md) · `ocean_inventory_analysis` | 仅参考 | 区域内共有多少示踪物 | 浓度与网格体积 | 总储量 |
| [中尺度结构关联](oceanmind-ant/ocean-mesoscale-organization-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_mesoscale_organization_analysis/SKILL.md) · `ocean_mesoscale_organization_analysis` | 仅参考 | 示踪物结构是否与锋或涡旋对应 | 示踪物、流场及锋涡诊断 | 结构关联分析 |
| [部分收支闭合](oceanmind-ant/ocean-partial-budget-closure/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_partial_budget_closure/SKILL.md) · `ocean_partial_budget_closure` | 仅参考 | 已知过程能解释多少示踪物变化 | 变化率及可计算过程项 | 部分收支与显式残差 |
| [速度场空间诊断](oceanmind-ant/ocean-spatial-diagnostics/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_spatial_diagnostics/SKILL.md) · `ocean_spatial_diagnostics` | 仅参考 | 流速、动能及涡度如何分布 | 水平速度分量与坐标 | 空间动力诊断图 |
| [层结与稳定度](oceanmind-ant/ocean-stratification-diagnostics/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_stratification_diagnostics/SKILL.md) · `ocean_stratification_diagnostics` | 仅参考 | 水柱稳定度随深度如何变化 | 多层温盐与深度 | 密度结构与浮力频率平方 |
| [输运分析](oceanmind-ant/ocean-transport-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_transport_analysis/SKILL.md) · `ocean_transport_analysis` | 仅参考 | 跨断面或分层的输运是多少 | 流速、断面几何及层厚 | 输运时序、流函数或分层量 |
| [水团分析](oceanmind-ant/ocean-watermass-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_watermass_analysis/SKILL.md) · `ocean_watermass_analysis` | 仅参考 | 温盐空间中有哪些水团特征 | 温盐剖面与密度 | 温盐图与等密度层统计 |

- **海流分量与合成流速** · `load_analysis_skill(name='ocean-spatiotemporal', topic='currents')`
  - 反向流抵消时矢量均值为零，向东流向为 90°。 复跑命令为 `python -m unittest backend.tests.test_ocean_analysis.OceanAnalysisTests.test_flow_cancellation_official_sound_speed_and_map_dates`。
- **温盐推算声速** · `load_analysis_skill(name='ocean-spatiotemporal', topic='sound_speed')`
  - 标准温盐压力输入的两个声速参考值与 1542.42641243、1530.80153544 m/s 一致。 复跑命令为 `python -m unittest backend.tests.test_ocean_analysis.OceanAnalysisTests.test_flow_cancellation_official_sound_speed_and_map_dates`。
- **跨断面体积输运** · `load_analysis_skill(name='ocean-spatiotemporal', topic='transect_transport')`
  - 适配 `ocean_transport_analysis` 的范围为跨断面体积输运及正方向核对。

## 统计诊断

| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |
| --- | --- | --- | --- | --- |
| [合成分析](oceanmind-ant/ocean-composite-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_composite_analysis/SKILL.md) · `ocean_composite_analysis` | 仅参考 | 指数正负位相的场如何不同 | 指数与同期目标场 | 正负位相合成场及差值 |
| [派生量 EOF](oceanmind-ant/ocean-derived-eof-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_eof_analysis/SKILL.md) · `ocean_derived_eof_analysis` | 仅参考 | 诊断量主要空间模态是什么 | 派生场时间序列 | 模态、主成分和方差贡献 |
| [派生量直方图](oceanmind-ant/ocean-derived-histogram-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_derived_histogram_analysis/SKILL.md) · `ocean_derived_histogram_analysis` | 仅参考 | 诊断量的取值如何分布 | 派生量样本与分箱 | 频数分布 |
| [经验正交函数分析](oceanmind-ant/ocean-eof-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_eof_analysis/SKILL.md) · `ocean_eof_analysis` | 仅参考 | 哪些空间模态解释主要变率 | 规则采样的时空场 | EOF、主成分及方差贡献 |
| [变量直方图](oceanmind-ant/ocean-histogram-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_histogram_analysis/SKILL.md) · `ocean_histogram_analysis` | 仅参考 | 一个或两个变量的频数如何分布 | 变量样本与分箱 | 一维或联合直方图 |
| [滞后相关](oceanmind-ant/ocean-lag-correlation/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_lag_correlation/SKILL.md) · `ocean_lag_correlation` | 仅参考 | 两个变量在哪个滞后下关联最强 | 时间对齐的两条序列 | 相关系数随滞后的变化 |
| [氧与叶绿素耦合](oceanmind-ant/ocean-oxygen-chla-coupling/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_oxygen_chla_coupling/SKILL.md) · `ocean_oxygen_chla_coupling` | 仅参考 | 氧与叶绿素变化是否同步 | 同期氧浓度和叶绿素 | 同步及滞后关系 |
| [代理反事实实验](oceanmind-ant/ocean-proxy-counterfactual-experiment/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_proxy_counterfactual_experiment/SKILL.md) · `ocean_proxy_counterfactual_experiment` | 仅参考 | 移除某类变率后结果如何变化 | 原始场与可分离分量 | 原始和代理对照结果 |
| [格点回归](oceanmind-ant/ocean-regression-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_regression_analysis/SKILL.md) · `ocean_regression_analysis` | 仅参考 | 空间场如何响应指数变化 | 格点序列与指数 | 回归系数场 |
| [功率谱分析](oceanmind-ant/ocean-spectral-analysis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_spectral_analysis/SKILL.md) · `ocean_spectral_analysis` | 仅参考 | 有哪些主要振荡周期 | 时间序列与采样间隔 | 功率谱 |


## 证据综合与报告

| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |
| --- | --- | --- | --- | --- |
| [海洋分析结论报告](ocean-analysis-report/SKILL.md) · Pisces · `ocean-analysis-report` | 已验证 | 如何将已有证据整理为报告 | 已交付图表、运行与事实记录 | 短摘要或完整分析 HTML |
| [环境健康评估](oceanmind-ant/ocean-environment-health-assessment/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_environment_health_assessment/SKILL.md) · `ocean_environment_health_assessment` | 仅参考 | 哪些诊断支持环境状况判断 | 环境指标与诊断证据 | 证据强度及局限 |
| [事件与前兆关联](oceanmind-ant/ocean-event-mechanism-linkage/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_event_mechanism_linkage/SKILL.md) · `ocean_event_mechanism_linkage` | 仅参考 | 事件是否伴随前兆或背景变化 | 事件记录与候选驱动场 | 前兆、滞后和背景差异 |
| [诊断证据综合](oceanmind-ant/ocean-evidence-synthesis/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_evidence_synthesis/SKILL.md) · `ocean_evidence_synthesis` | 仅参考 | 多项诊断支持哪些解释 | 代理诊断与对照实验 | 分级证据陈述 |
| [候选机制排序](oceanmind-ant/ocean-mechanism-ranking/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_mechanism_ranking/SKILL.md) · `ocean_mechanism_ranking` | 仅参考 | 哪种机制与诊断证据更一致 | 多个候选机制的代理诊断 | 有依据的机制排序 |
| [环境管理建议](oceanmind-ant/ocean-policy-recommendation/SKILL.md) · [OceanMind 原文](https://github.com/YangLabHKUST/OceanMind/blob/21517d0f8ab1e93b621308c17a847dd6885f9f70/skills/ocean_policy_recommendation/SKILL.md) · `ocean_policy_recommendation` | 仅参考 | 现有证据支持哪些管理措施 | 已完成的环境诊断 | 与证据强度相称的建议 |

- **海洋分析结论报告** · `POST /v1/conversations/{conversation_id}/reports`
  - 核对短摘要与完整报告的原表定位、证据跳转及下载。 复跑命令为 `python -m unittest backend.tests.test_reports.ReportTests.test_snapshot_clarification_version_and_download`。

## 维护方法

在仓库根目录使用项目 Python 运行以下命令。

1. 在自建技能下编写规程，在 `skills/catalog.json` 登记一个主分类、真实入口、所需工具和中英文关键词。变量与地域变体优先沿用同一专题。
2. 适配 OceanMind 时保留上游快照，另建本地规程，在 adaptations 写入上游 ID 和已覆盖范围。固定超阈值事件与按多年同期基准判定的海洋热浪分别登记。
3. 运行 `python -m backend.skill_catalog build` 更新此页，再运行 `python -m backend.skill_catalog check`。如本机存在 skills/oceanmind-upstream，检查会同时核对其完整 ID 集与文件摘要。
4. 用 `python -m backend.skill_catalog diff --repo /path/to/OceanMind --commit <40位提交号>` 列出新提交与目录的差异及关联专题。复核后更新固定链接、摘要和本机快照，再生成目录。
5. 晋升已验证时登记可复跑的测试名称和实际断言范围。例如均匀流断面反向应反号，同月距平应核对分组、单位与目标减基准的数值。上游版本更新独立于本地验证状态。
