---
name: ocean-preprocessing
description: 'Preprocesses an ocean field before downstream analysis. Typical request or input: Raw field with
  requested filtering, smoothing, anomaly removal, climatology replacement, or preprocessing operation.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_preprocessing
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Preprocessing

## Inputs and outputs

- Inputs — Raw field with requested filtering, smoothing, anomaly removal, climatology replacement, or preprocessing operation.
- Outputs — Preprocessed data field for downstream use.

## When to choose another workflow

- Use analysis skills directly when no explicit preprocessing operation is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
