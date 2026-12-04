---
name: ocean-front-detection
description: 'Detects fronts from temperature or salinity gradients on a target day and region. Typical request
  or input: Temperature or salinity field for a date or short time window, region, and optional depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_front_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Front Detection

## Inputs and outputs

- Inputs — Temperature or salinity field for a date or short time window, region, and optional depth selection.
- Outputs — Front mask or front detection map.

## When to choose another workflow

- Use spatial diagnostics for velocity fronts or current structure diagnostics without tracer-gradient front detection.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
