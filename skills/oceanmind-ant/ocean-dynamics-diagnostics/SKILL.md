---
name: ocean-dynamics-diagnostics
description: 'Computes map-ready ocean dynamical diagnostics from velocity fields, including relative vorticity,
  strain, divergence, Rossby number, kinetic energy, and Richardson number. Typical request or input: Velocity
  fields u and v, and optionally temperature/salinity for density-dependent diagnostics, with region, time,
  depth, and seasonal aggregation.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_dynamics_diagnostics
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Dynamics Diagnostics

## Inputs and outputs

- Inputs — Velocity fields u and v, and optionally temperature/salinity for density-dependent diagnostics, with region, time, depth, and seasonal aggregation.
- Outputs — 2D map-ready dynamical diagnostic fields.

## When to choose another workflow

- Use [ocean-derived-hovmoller-analysis](../ocean-derived-hovmoller-analysis/SKILL.md) for time-depth or Hovmoller output.
- Use derived_profile or derived_timeseries for profile or time-series outputs.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
