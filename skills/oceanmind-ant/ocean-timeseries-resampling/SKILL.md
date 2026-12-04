---
name: ocean-timeseries-resampling
description: 'Extracts a regional mean time series and resamples it to a coarser temporal resolution. Typical
  request or input: Raw variable with region, time range, depth selection, and requested weekly, monthly, seasonal,
  or other temporal aggregation.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_timeseries_resampling
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Timeseries Resampling

## Inputs and outputs

- Inputs — Raw variable with region, time range, depth selection, and requested weekly, monthly, seasonal, or other temporal aggregation.
- Outputs — Resampled or downsampled time series.

## When to choose another workflow

- Use [ocean-timeseries](../ocean-timeseries/SKILL.md) for native-resolution time series without resampling.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
