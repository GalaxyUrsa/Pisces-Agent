---
name: ocean-profile-analysis
description: 'Extracts a vertical profile of a raw ocean variable at a point or over a region. Typical request
  or input: Raw variable with point or region selection, time selection, and vertical profile request.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_profile_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Vertical Profile Analysis

## Inputs and outputs

- Inputs — Raw variable with point or region selection, time selection, and vertical profile request.
- Outputs — Vertical profile of a raw variable.

## When to choose another workflow

- Use derived_profile_analysis for derived diagnostics and hovmoller_analysis for time-depth diagrams.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
