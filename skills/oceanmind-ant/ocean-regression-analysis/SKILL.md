---
name: ocean-regression-analysis
description: 'Regresses a gridded ocean field onto an internally built index time series. Typical request or
  input: Target gridded variable plus index definition, region, time range, depth selection, and optional lag
  or anomaly intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_regression_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Regression Analysis

## Inputs and outputs

- Inputs — Target gridded variable plus index definition, region, time range, depth selection, and optional lag or anomaly intent.
- Outputs — Spatial regression map and regression summary.

## When to choose another workflow

- Use lag_correlation for lag-correlation curves and composite_analysis for phase composites.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
