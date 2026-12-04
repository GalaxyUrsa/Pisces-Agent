---
name: ocean-partial-budget-closure
description: 'Assembles a compact partial tracer budget and keeps the residual visible. Typical request or
  input: Tracer plus available u/v and optional supporting fields with region, time range, and depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_partial_budget_closure
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Partial Budget Closure

## Inputs and outputs

- Inputs — Tracer plus available u/v and optional supporting fields with region, time range, and depth selection.
- Outputs — Partial budget closure card with residual and term magnitudes.

## When to choose another workflow

- Use budget_analysis for full process-oriented tendency analysis or horizontal_advection_attribution for advection-only attribution.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
