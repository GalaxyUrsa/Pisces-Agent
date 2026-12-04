---
name: ocean-eddy-tracking
description: Links detected eddies across time using velocity fields and nearest-neighbor tracking. Use for
  eddy tracks and trajectory summaries from time sequences of eastward and northward velocity.
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_eddy_tracking
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Eddy Tracking

## Inputs and outputs

- Inputs — Time sequences of `u` and `v` velocity fields for the selected region and period.
- Outputs — Eddy tracks and trajectory summaries.

## When to choose another workflow

- Use [ocean-eddy-detection](../ocean-eddy-detection/SKILL.md) for a single-date eddy map or event list.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.
The documented tracking call accepts the loaded `u` and `v` fields. Verify the tool contract before supplying detection or linking parameters.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
