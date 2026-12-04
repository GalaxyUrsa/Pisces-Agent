---
name: ocean-evidence-synthesis
description: 'Runs proxy diagnostics and counterfactual experiments to produce graded evidence statements.
  Typical request or input: Mechanism, causal support, or evidence-strength question with available tracer,
  event, or diagnostic fields.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_evidence_synthesis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Evidence Synthesis

## Inputs and outputs

- Inputs — Mechanism, causal support, or evidence-strength question with available tracer, event, or diagnostic fields.
- Outputs — Evidence synthesis separating supported, limited, and untestable claims.

## When to choose another workflow

- Use mechanism_ranking for a ranked mechanism list and specific analysis skills for direct computations.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
