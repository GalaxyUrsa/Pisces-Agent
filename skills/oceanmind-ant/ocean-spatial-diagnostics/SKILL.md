---
name: ocean-spatial-diagnostics
description: 'Computes map-ready velocity-derived spatial fields from u and v, including current speed, kinetic
  energy, eddy kinetic energy, strain, divergence, and Rossby number. Typical request or input: Velocity fields
  u and v with region, time range, depth selection, and current-speed, kinetic-energy, strain, divergence,
  Rossby, or intensity intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_spatial_diagnostics
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Spatial Diagnostics

## Inputs and outputs

- Inputs — Velocity fields u and v with region, time range, depth selection, and current-speed, kinetic-energy, strain, divergence, Rossby, or intensity intent.
- Outputs — 2D map-ready velocity-derived spatial field.

## When to choose another workflow

- Use [ocean-dynamics-diagnostics](../ocean-dynamics-diagnostics/SKILL.md) for relative vorticity or Richardson number.
- Use derived_hovmoller or derived_timeseries for non-map outputs.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
