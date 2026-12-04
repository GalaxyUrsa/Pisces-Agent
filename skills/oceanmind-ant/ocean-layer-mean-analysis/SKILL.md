---
name: ocean-layer-mean-analysis
description: 'Computes a depth-averaged mean between fixed numeric depths or supported dynamic boundary fields.
  Typical request or input: Raw variable with explicit upper/lower depth bounds, MLD/thermocline boundary fields,
  region, and time range.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_layer_mean_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Layer Mean Analysis

## Inputs and outputs

- Inputs — Raw variable with explicit upper/lower depth bounds, MLD/thermocline boundary fields, region, and time range.
- Outputs — Layer-mean field, map, or time series for a raw variable.

## When to choose another workflow

- Use mixed_layer_mean_analysis when the layer is the dynamically diagnosed mixed layer.
- Use derived_* skills for derived diagnostic layer means.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
