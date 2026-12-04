---
name: ocean-lag-correlation
description: 'Computes lag correlation between two ocean variables over a region and time period. Typical request
  or input: Two variables or indices with region, time range, depth selections, lag range, and optional detrending/anomaly
  intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_lag_correlation
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Lag Correlation Analysis

## Inputs and outputs

- Inputs — Two variables or indices with region, time range, depth selections, lag range, and optional detrending/anomaly intent.
- Outputs — Lag-correlation curve or lag relationship summary.

## When to choose another workflow

- Use regression_analysis for spatial regression maps and coupling-specific skills for dedicated oxygen-chlorophyll coupling.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
