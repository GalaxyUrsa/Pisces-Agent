---
name: ocean-mixed-layer-mean-analysis
description: 'Computes the mean of a raw ocean variable over the dynamically diagnosed mixed layer. Typical
  request or input: Raw variable plus temperature/salinity context needed to diagnose mixed-layer depth over
  region and time.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_mixed_layer_mean_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Mixed-Layer Mean Analysis

## Inputs and outputs

- Inputs — Raw variable plus temperature/salinity context needed to diagnose mixed-layer depth over region and time.
- Outputs — Mixed-layer mean field, map, or time series.

## When to choose another workflow

- Use layer_mean_analysis for fixed-depth layers or non-mixed-layer feature bounds.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
