---
name: ocean-vertical-integral
description: 'Computes a vertically integrated proxy of a raw ocean variable over a depth range. Typical request
  or input: Raw variable with explicit depth range, region, time range, and vertical integration intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_vertical_integral
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Vertical Integral Analysis

## Inputs and outputs

- Inputs — Raw variable with explicit depth range, region, time range, and vertical integration intent.
- Outputs — Vertically integrated field, map, or time series proxy.

## When to choose another workflow

- Use layer_mean_analysis for depth-averaged means and transport_analysis for physical transport integrals.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
