---
name: ocean-watermass-event-association
description: 'Diagnoses whether event hotspots are organized by named water masses. Typical request or input:
  Event type, detection variables, temperature/salinity for water-mass classification, region, time range,
  and tiling intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_watermass_event_association
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Watermass Event Association

## Inputs and outputs

- Inputs — Event type, detection variables, temperature/salinity for water-mass classification, region, time range, and tiling intent.
- Outputs — Tile-level water-mass association summary for event hotspots, hotspot tile map, dominant-watermass tile map, and T-S diagram.

## When to choose another workflow

- Use watermass_analysis for water-mass diagnostics without events and event_frequency_map for hotspot maps without water-mass association.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
