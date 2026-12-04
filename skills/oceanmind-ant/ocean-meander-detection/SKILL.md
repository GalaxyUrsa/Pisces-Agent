---
name: ocean-meander-detection
description: 'Detects high-curvature meander-like current structures from u and v. Typical request or input:
  Velocity fields u and v over a region/time/depth selection with meander or high-curvature current intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_meander_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Meander Detection

## Inputs and outputs

- Inputs — Velocity fields u and v over a region/time/depth selection with meander or high-curvature current intent.
- Outputs — Meander detection mask or meander structure map.

## When to choose another workflow

- Use jet_detection for jet cores and eddy_detection for closed eddy structures.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
