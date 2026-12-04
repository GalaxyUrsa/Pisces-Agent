---
name: ocean-event-mechanism-linkage
description: 'Links detected events to precursor fields, lead-lag structure, and background contrasts. Typical
  request or input: Event type plus candidate driver fields, region, time range, depth, and lead-lag or precursor
  intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_event_mechanism_linkage
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Event Mechanism Linkage

## Inputs and outputs

- Inputs — Event type plus candidate driver fields, region, time range, depth, and lead-lag or precursor intent.
- Outputs — Mechanism linkage evidence including precursor composites, lead-lag regression, and event/background contrasts.

## When to choose another workflow

- Use event detection or event statistics skills when the user only asks where or when events occur.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
