---
name: ocean-eutrophication-detection
description: 'Detects persistent eutrophication-like events from chlorophyll anomalies with optional oxygen
  support. Typical request or input: Chlorophyll field and optional oxygen field over a multi-day window with
  eutrophication thresholds and region/depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_eutrophication_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Eutrophication Detection

## Inputs and outputs

- Inputs — Chlorophyll field and optional oxygen field over a multi-day window with eutrophication thresholds and region/depth selection.
- Outputs — Eutrophication burden map, event-days map, and event detection artifacts.

## When to choose another workflow

- Use bloom_detection for chlorophyll bloom events without anomaly/oxygen eutrophication framing.
- Use event_frequency_map for hotspot/frequency maps.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
- [ocean-event-frequency-map](../ocean-event-frequency-map/SKILL.md)
- [ocean-event-count-timeseries](../ocean-event-count-timeseries/SKILL.md)
