---
name: ocean-trend-analysis
description: 'Computes linear trend of a raw ocean variable over a specified time range. Typical request or
  input: Raw variable with region, time range, depth or vertical mode, and trend intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_trend_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Trend Analysis

## Inputs and outputs

- Inputs — Raw variable with region, time range, depth or vertical mode, and trend intent.
- Outputs — Regional time-series trend or pixel-wise spatial trend map.

## When to choose another workflow

- Use derived_timeseries or derived_spatial_field for trends of derived diagnostics.
- Use climatology or anomaly skills when trend is not requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
