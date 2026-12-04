---
name: ocean-watermass-analysis
description: 'Runs water-mass workflows including T-S diagrams, isopycnal surfaces, and isopycnal layer means.
  Typical request or input: Temperature and salinity, and optionally another variable, with region, time range,
  depth selection, and water-mass or isopycnal intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_watermass_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Watermass Analysis

## Inputs and outputs

- Inputs — Temperature and salinity, and optionally another variable, with region, time range, depth selection, and water-mass or isopycnal intent.
- Outputs — T-S diagram, isopycnal surface, or isopycnal layer-mean result.

## When to choose another workflow

- Use stratification_diagnostics for generic stability/density structure without water-mass framing.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
