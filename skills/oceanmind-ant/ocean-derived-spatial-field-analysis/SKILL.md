---
name: ocean-derived-spatial-field-analysis
description: 'Computes a derived diagnostic field and converts it to a map-ready spatial field. Typical request
  or input: Derived diagnostic request with source variables, region, time range, depth selection, optional
  feature-depth or layer-mean controls.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_spatial_field_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived Spatial Field Analysis

## Inputs and outputs

- Inputs — Derived diagnostic request with source variables, region, time range, depth selection, optional feature-depth or layer-mean controls.
- Outputs — 2D map-ready field for a derived diagnostic.

## When to choose another workflow

- Use [ocean-dynamics-diagnostics](../ocean-dynamics-diagnostics/SKILL.md) for its specialized map-ready relative-vorticity, Rossby, divergence, strain, and Richardson workflows.
- Use derived_hovmoller, derived_profile, or derived_timeseries for non-map outputs.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
