---
name: ocean-event-comparison
description: 'Compares supported ocean events between two distinct time periods. Typical request or input:
  Event type, variable, region, depth, and two explicit comparison periods.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_event_comparison
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Event Period Comparison

## Inputs and outputs

- Inputs — Event type, variable, region, depth, and two explicit comparison periods.
- Outputs — Period comparison summary of event count and mean intensity.

## When to choose another workflow

- Use event_statistics for one-period summaries and event_frequency_map for hotspot maps.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
