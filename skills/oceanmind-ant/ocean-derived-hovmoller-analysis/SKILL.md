---
name: ocean-derived-hovmoller-analysis
description: 'Computes u/v-derived diagnostics such as current speed or relative vorticity and builds time-depth,
  time-lon, or time-lat Hovmoller diagrams with masks. Typical request or input: Derived diagnostic request
  such as current speed, surface current speed, relative vorticity, shear, strain, or Rossby number; may include
  polygon mask, isobath mask, region, time range, and depth axis.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_hovmoller_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived Hovmoller Analysis

## Inputs and outputs

- Inputs — Derived diagnostic request such as current speed, surface current speed, relative vorticity, shear, strain, or Rossby number; may include polygon mask, isobath mask, region, time range, and depth axis.
- Outputs — Time-depth, time-lon, or time-lat Hovmoller diagram for a derived diagnostic.
- Source variables — `u`, `v`.

## When to choose another workflow

- Use [ocean-dynamics-diagnostics](../ocean-dynamics-diagnostics/SKILL.md) for 2D map-ready relative-vorticity diagnostics.
- Use derived_spatial_field for map output and derived_timeseries for time-series output.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
