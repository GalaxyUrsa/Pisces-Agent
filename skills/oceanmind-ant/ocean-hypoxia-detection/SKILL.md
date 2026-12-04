---
name: ocean-hypoxia-detection
description: 'Detects hypoxia events from oxygen and produces hypoxia summary maps. Typical request or input:
  Oxygen field over a multi-day window with oxygen threshold, duration, bottom or depth selection, region,
  and masks.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_hypoxia_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Hypoxia Detection

## Inputs and outputs

- Inputs — Oxygen field over a multi-day window with oxygen threshold, duration, bottom or depth selection, region, and masks.
- Outputs — Hypoxic-days map, oxygen-deficit burden map, and event detection artifacts.

## When to choose another workflow

- Use event_frequency_map for hotspot/frequency maps.
- Use oxygen trend or timeseries skills when no hypoxia event detection is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
- [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md)
- [ocean-event-count-timeseries](../ocean-event-count-timeseries/SKILL.md)
