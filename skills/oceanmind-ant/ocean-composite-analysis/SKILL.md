---
name: ocean-composite-analysis
description: 'Builds an internal index and computes positive, negative, and difference composites of a target
  field. Typical request or input: Target field plus index definition, phase threshold, region, time range,
  and optional lag or season.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_composite_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Composite Analysis

## Inputs and outputs

- Inputs — Target field plus index definition, phase threshold, region, time range, and optional lag or season.
- Outputs — Composite maps or fields for positive phase, negative phase, and phase difference.

## When to choose another workflow

- Use regression or correlation skills when the user asks for continuous relationship strength rather than phase composites.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
