---
name: ocean-anomaly-analysis
description: 'Computes anomalies of a raw ocean variable relative to a climatological baseline. Typical request
  or input: Raw variable such as temperature, salinity, oxygen, or chlorophyll with region, time range, depth
  or vertical mode, and optional climatology baseline.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_anomaly_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Anomaly Analysis

## Inputs and outputs

- Inputs — Raw variable such as temperature, salinity, oxygen, or chlorophyll with region, time range, depth or vertical mode, and optional climatology baseline.
- Outputs — Regional anomaly time series or spatial anomaly map.

## When to choose another workflow

- Use trend, climatology, event, or derived-diagnostic skills when the requested product is not an anomaly.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
