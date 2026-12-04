---
name: ocean-timeseries
description: 'Analyzes temporal evolution of a raw ocean variable over a region or point. Typical request or
  input: Raw variable with region or point selection, time range, depth or vertical-feature selection, and
  temporal evolution intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_timeseries
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Time Series Analysis

## Inputs and outputs

- Inputs — Raw variable with region or point selection, time range, depth or vertical-feature selection, and temporal evolution intent.
- Outputs — Raw-variable time series, regional mean series, point series, or simple time-series summary.

## When to choose another workflow

- Use derived_timeseries_analysis for derived diagnostics and event_count_timeseries for event activity counts.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
