---
name: ocean-jet-detection
description: 'Detects jet-like current cores from u and v velocity fields. Typical request or input: Velocity
  fields u and v over a region/time/depth selection with jet or current-core intent.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_jet_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Jet Detection

## Inputs and outputs

- Inputs — Velocity fields u and v over a region/time/depth selection with jet or current-core intent.
- Outputs — Jet detection mask, jet core map, or jet summary metrics.

## When to choose another workflow

- Use spatial_diagnostics for generic current speed maps and meander_detection for curvature structures.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
