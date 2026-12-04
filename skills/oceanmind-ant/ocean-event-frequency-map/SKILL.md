---
name: ocean-event-frequency-map
description: 'Detects supported events and converts them into a gridded hotspot or frequency map. Typical request
  or input: Event type such as heatwave, bloom, hypoxia, upwelling, or eutrophication with region, time range,
  depth, and event thresholds.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_event_frequency_map
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Event Frequency Map

## Inputs and outputs

- Inputs — Event type such as heatwave, bloom, hypoxia, upwelling, or eutrophication with region, time range, depth, and event thresholds.
- Outputs — Gridded event-frequency or hotspot map.

## When to choose another workflow

- Use event detection skills for burden, exposure, persistence-days, cumulative-severity, or event-days summary maps.
- Use event_count_timeseries for temporal event activity.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
