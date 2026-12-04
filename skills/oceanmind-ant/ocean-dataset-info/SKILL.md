---
name: ocean-dataset-info
description: 'Answers questions about the active dataset metadata, variables, coverage, and configuration.
  Typical request or input: Dataset metadata questions about variables, aliases, spatial extent, temporal coverage,
  depth range, backend, chunks, or paths.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_dataset_info
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Dataset Info

## Inputs and outputs

- Inputs — Dataset metadata questions about variables, aliases, spatial extent, temporal coverage, depth range, backend, chunks, or paths.
- Outputs — Dataset information response without running scientific analysis tools.

## When to choose another workflow

- Do not use for compute, plot, detect, trend, map, profile, or time-series analysis requests.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
