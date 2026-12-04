---
name: ocean-mechanism-ranking
description: 'Computes proxy diagnostics and ranks candidate mechanisms into an ordered mechanism card. Typical
  request or input: Mechanism attribution question with event, tracer, or proxy diagnostics and candidate drivers.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_mechanism_ranking
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Mechanism Ranking

## Inputs and outputs

- Inputs — Mechanism attribution question with event, tracer, or proxy diagnostics and candidate drivers.
- Outputs — Ranked mechanism support card.

## When to choose another workflow

- Use evidence_synthesis for graded claim support and specific diagnostic skills for single computations.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
