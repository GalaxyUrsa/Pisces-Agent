---
name: ocean-hovmoller-analysis
description: 'Builds Hovmoller diagrams for raw ocean variables only. Typical request or input: Raw scalar
  variable with region or fixed coordinate, time range, depth selection, and diagram type time-depth, time-lon,
  or time-lat.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_hovmoller_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Hovmoller Analysis

## Inputs and outputs

- Inputs — Raw scalar variable with region or fixed coordinate, time range, depth selection, and diagram type time-depth, time-lon, or time-lat.
- Outputs — Time-depth, time-lon, or time-lat Hovmoller diagram for a raw variable.

## When to choose another workflow

- Use [ocean-derived-hovmoller-analysis](../ocean-derived-hovmoller-analysis/SKILL.md) for vorticity, current speed, surface current speed, shear, strain, or other derived diagnostics, even when the source variables are u and v.
- Use section_analysis for transect-based Hovmoller diagrams.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
