---
name: ocean-derived-histogram-analysis
description: 'Computes a derived diagnostic field and builds a histogram of that diagnostic. Typical request
  or input: Derived diagnostic request with source variables, region, time range, vertical selection, and histogram
  binning intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_histogram_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived Histogram Analysis

## Inputs and outputs

- Inputs — Derived diagnostic request with source variables, region, time range, vertical selection, and histogram binning intent.
- Outputs — One-dimensional or two-dimensional histogram of a derived diagnostic field.

## When to choose another workflow

- Use [ocean-histogram-analysis](../ocean-histogram-analysis/SKILL.md) for histograms of raw variables.
- Use map or time-series skills when distribution output is not requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
