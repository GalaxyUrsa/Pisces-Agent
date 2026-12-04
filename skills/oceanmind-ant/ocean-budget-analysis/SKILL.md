---
name: ocean-budget-analysis
description: 'Diagnoses process-oriented tracer budget terms from tracer and velocity fields. Typical request
  or input: Tracer variable plus u and v velocity over a region, time range, and depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_budget_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Budget Analysis

## Inputs and outputs

- Inputs — Tracer variable plus u and v velocity over a region, time range, and depth selection.
- Outputs — Partial budget diagnostics comparing local tendency, advection, residuals, or ranked process terms.

## When to choose another workflow

- Use simple trend, anomaly, or spatial field skills when no process budget or tendency attribution is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
