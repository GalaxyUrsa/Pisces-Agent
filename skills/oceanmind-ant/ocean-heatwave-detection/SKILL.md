---
name: ocean-heatwave-detection
description: 'Detects marine heatwave events from temperature and produces heatwave burden or event-days maps.
  Typical request or input: Temperature field over a multi-day window with heatwave percentile threshold, duration,
  region, depth, and masks.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_heatwave_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Heatwave Detection

## Inputs and outputs

- Inputs — Temperature field over a multi-day window with heatwave percentile threshold, duration, region, depth, and masks.
- Outputs — Marine heatwave burden map, heatwave event-days map, and event detection artifacts.

## When to choose another workflow

- Use [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md) for hotspot/frequency maps.
- Use trend or anomaly skills when no heatwave event detection is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.
Confirm how the tool constructs its percentile threshold and which reference period it uses before describing detections as marine heatwaves.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
- [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md)
- [ocean-event-count-timeseries](../ocean-event-count-timeseries/SKILL.md)
