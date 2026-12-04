---
name: ocean-eddy-detection
description: 'Detect ocean eddies from eastward and northward velocity fields at task-selected times and depths.
  Typical request or input: Aligned u and v velocity fields over a specified region, time, and depth scope.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_eddy_detection
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Eddy Detection

## Inputs and outputs

- Inputs — Aligned u and v velocity fields over a specified region, time, and depth scope.
- Outputs — Per-slice eddy events, statistics, masks, Okubo–Weiss and vorticity fields.

## When to choose another workflow

- Use [ocean-eddy-tracking](../ocean-eddy-tracking/SKILL.md) for trajectories through time.
- Use dynamics diagnostics for a vorticity map without eddy detection.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
