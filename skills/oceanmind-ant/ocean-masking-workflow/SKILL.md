---
name: ocean-masking-workflow
description: 'Builds polygon, isobath, or combined masks and applies them before map or time-series analysis.
  Typical request or input: Explicit non-rectangular region, drawn polygon, isobath threshold, bathymetry condition,
  or combined analysis mask.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_masking_workflow
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Masking Workflow

## Inputs and outputs

- Inputs — Explicit non-rectangular region, drawn polygon, isobath threshold, bathymetry condition, or combined analysis mask.
- Outputs — Masked spatial field or masked time series for a raw variable.

## When to choose another workflow

- Use a domain skill with built-in mask support when the requested diagnostic or event workflow is otherwise clear.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.
