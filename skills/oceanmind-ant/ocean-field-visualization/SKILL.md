---
name: ocean-field-visualization
description: 'Loads a raw physical or biogeochemical variable and returns the field container unchanged. Typical
  request or input: Raw variable with region, time range, and optional depth range when the user wants to inspect
  or pass through the data.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_field_visualization
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Raw Field Loading

## Inputs and outputs

- Inputs — Raw variable with region, time range, and optional depth range when the user wants to inspect or pass through the data.
- Outputs — Raw data container for visualization or downstream analysis.

## When to choose another workflow

- Use spatial_field_analysis for map-ready aggregation and timeseries/profile skills for reduced outputs.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
