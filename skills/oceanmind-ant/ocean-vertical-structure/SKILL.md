---
name: ocean-vertical-structure
description: 'Diagnoses mixed-layer, thermocline, and pycnocline depth features of the water column. Typical
  request or input: Temperature and salinity fields with region, time range, and vertical-structure overview
  intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_vertical_structure
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Vertical Structure Analysis

## Inputs and outputs

- Inputs — Temperature and salinity fields with region, time range, and vertical-structure overview intent.
- Outputs — Mixed-layer depth, thermocline depth, and pycnocline depth diagnostic artifacts.

## When to choose another workflow

- Use stratification_diagnostics for broader density/stability mechanism analysis.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
