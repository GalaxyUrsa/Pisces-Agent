---
name: ocean-horizontal-advection-attribution
description: 'Attributes tracer changes to horizontal advection using tracer and velocity fields. Typical request
  or input: Tracer field plus u and v velocity over region, time range, and depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_horizontal_advection_attribution
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Horizontal Advection Attribution

## Inputs and outputs

- Inputs — Tracer field plus u and v velocity over region, time range, and depth selection.
- Outputs — Horizontal advection time series, map, or attribution diagnostic.

## When to choose another workflow

- Use budget_analysis for broader partial budgets and mechanism_ranking for multi-mechanism scoring.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
