---
name: ocean-spectral-analysis
description: 'Computes a one-dimensional power spectrum from an ocean time series. Typical request or input:
  Raw variable or index time series with region, time range, depth selection, and dominant-period or variance-by-timescale
  question.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_spectral_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Spectral Analysis

## Inputs and outputs

- Inputs — Raw variable or index time series with region, time range, depth selection, and dominant-period or variance-by-timescale question.
- Outputs — Power spectrum and dominant-period summary.

## When to choose another workflow

- Use timeseries_analysis when no frequency or spectrum output is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
