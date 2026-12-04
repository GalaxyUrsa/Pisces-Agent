---
name: ocean-spatial-field-analysis
description: 'Converts a raw ocean variable into a map-ready two-dimensional spatial field. Typical request
  or input: Raw variable with region, time range, depth selection, optional polygon mask, temporal aggregation,
  or feature-depth controls.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_spatial_field_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Spatial Field Analysis

## Inputs and outputs

- Inputs — Raw variable with region, time range, depth selection, optional polygon mask, temporal aggregation, or feature-depth controls.
- Outputs — 2D map-ready field for a raw variable.

## When to choose another workflow

- Use [ocean-dynamics-diagnostics](../ocean-dynamics-diagnostics/SKILL.md) or derived_spatial_field_analysis for derived velocity diagnostics.
- Use timeseries, profile, histogram, or Hovmoller skills for non-map outputs.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
