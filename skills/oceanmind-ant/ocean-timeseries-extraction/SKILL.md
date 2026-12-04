---
name: ocean-timeseries-extraction
description: 'Extracts a time series directly from a tightly loaded 4D data field. Typical request or input:
  Raw variable with already constrained spatial extent and time range, usually from a narrow load step.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_timeseries_extraction
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Timeseries Extraction

## Inputs and outputs

- Inputs — Raw variable with already constrained spatial extent and time range, usually from a narrow load step.
- Outputs — Direct extracted time series without extra spatial aggregation configuration.

## When to choose another workflow

- Use [ocean-timeseries](../ocean-timeseries/SKILL.md) for ordinary regional or point time-series analysis.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
