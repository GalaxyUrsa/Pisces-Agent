---
name: ocean-event-statistics
description: 'Detects supported events and computes statistical summaries. Typical request or input: Event
  type, variable, region, depth, time range, thresholds, and grouping or summary statistics request.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_event_statistics
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Event Statistics

## Inputs and outputs

- Inputs — Event type, variable, region, depth, time range, thresholds, and grouping or summary statistics request.
- Outputs — Event statistics table or summary metrics.

## When to choose another workflow

- Use event_frequency_map for gridded hotspot maps and event_count_timeseries for count time series.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
