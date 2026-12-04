---
name: ocean-climatology-analysis
description: 'Computes climatological mean state or seasonal cycle for a raw ocean variable. Typical request
  or input: Raw variable with multi-year time range, region, depth or vertical mode, and optional monthly or
  seasonal grouping.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_climatology_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Climatology Analysis

## Inputs and outputs

- Inputs — Raw variable with multi-year time range, region, depth or vertical mode, and optional monthly or seasonal grouping.
- Outputs — Climatology time series, seasonal cycle, or climatological spatial map.

## When to choose another workflow

- Use anomaly when comparing observations to climatology.
- Use trend when the user asks for change over time.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
