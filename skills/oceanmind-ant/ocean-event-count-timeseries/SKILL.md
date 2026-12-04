---
name: ocean-event-count-timeseries
description: 'Detects supported events and converts them into an event-count time series. Typical request or
  input: Event type, variable, region, depth, time window, and optional grouping interval.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_event_count_timeseries
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Event Count Timeseries

## Inputs and outputs

- Inputs — Event type, variable, region, depth, time window, and optional grouping interval.
- Outputs — Time series of event counts or event activity.

## When to choose another workflow

- Use event_frequency_map for spatial hotspot/frequency maps.
- Use event detection skills for event-days or burden maps.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
