---
name: ocean-derived-timeseries-analysis
description: 'Computes a derived diagnostic field and analyzes its time series. Typical request or input: Derived
  diagnostic source variables with region or point selection, time range, depth or layer selection, and optional
  vertical feature rules.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_timeseries_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived Time Series Analysis

## Inputs and outputs

- Inputs — Derived diagnostic source variables with region or point selection, time range, depth or layer selection, and optional vertical feature rules.
- Outputs — Time series or trend-ready series of a derived diagnostic.

## When to choose another workflow

- Use [ocean-timeseries](../ocean-timeseries/SKILL.md) for raw-variable time series.
- Use derived_hovmoller for time-depth diagrams and derived_spatial_field for maps.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
