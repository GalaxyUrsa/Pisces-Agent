---
name: ocean-bloom-detection
description: 'Detects sustained algal bloom events from chlorophyll and produces bloom summary maps. Typical
  request or input: Chlorophyll field over a multi-day window with optional absolute bloom threshold, duration,
  region, depth, and masks.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_bloom_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Algal Bloom Detection

## Inputs and outputs

- Inputs — Chlorophyll field over a multi-day window with optional absolute bloom threshold, duration, region, depth, and masks.
- Outputs — Bloom burden map, bloom event-days map, and event detection artifacts.

## When to choose another workflow

- Use [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md) for hotspot/frequency maps.
- Use raw chlorophyll trend or timeseries skills when no bloom event detection is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
- [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md)
- [ocean-event-count-timeseries](../ocean-event-count-timeseries/SKILL.md)
