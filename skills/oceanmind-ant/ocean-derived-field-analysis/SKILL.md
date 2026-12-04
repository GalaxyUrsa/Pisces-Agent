---
name: ocean-derived-field-analysis
description: 'Computes a derived diagnostic field as the final product. Typical request or input: Source variables
  needed for a derived diagnostic such as u/v for vorticity or speed, or temp/salt for density-related diagnostics.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_field_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived Field Analysis

## Inputs and outputs

- Inputs — Source variables needed for a derived diagnostic such as u/v for vorticity or speed, or temp/salt for density-related diagnostics.
- Outputs — Derived diagnostic data container without reducing to a map, time series, profile, histogram, EOF, or Hovmoller.

## When to choose another workflow

- Use derived_spatial_field, derived_timeseries, derived_profile, derived_histogram, derived_eof, or derived_hovmoller when a specific output shape is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
