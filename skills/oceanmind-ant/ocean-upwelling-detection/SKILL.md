---
name: ocean-upwelling-detection
description: 'Detects persistent cold-anomaly events associated with upwelling and produces summary maps. Typical
  request or input: Temperature or upwelling proxy field over a multi-day window with cold-anomaly threshold,
  duration, region, depth, and masks.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_upwelling_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Upwelling Detection

## Inputs and outputs

- Inputs — Temperature or upwelling proxy field over a multi-day window with cold-anomaly threshold, duration, region, depth, and masks.
- Outputs — Upwelling burden map, event-days map, and event detection artifacts.

## When to choose another workflow

- Use event_frequency_map for hotspot/frequency maps and anomaly/trend skills for non-event cold anomalies.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
- [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md)
- [ocean-event-count-timeseries](../ocean-event-count-timeseries/SKILL.md)
