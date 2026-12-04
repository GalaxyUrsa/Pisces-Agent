---
name: ocean-histogram-analysis
description: 'Computes one-dimensional or two-dimensional histograms from raw ocean variables. Typical request
  or input: Raw variable with region, time range, depth or vertical mode, and histogram binning or variable-pair
  intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_histogram_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Histogram Analysis

## Inputs and outputs

- Inputs — Raw variable with region, time range, depth or vertical mode, and histogram binning or variable-pair intent.
- Outputs — 1D or 2D histogram of raw variable values.

## When to choose another workflow

- Use derived_histogram_analysis for histograms of derived diagnostics.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
