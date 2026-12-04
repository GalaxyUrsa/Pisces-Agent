---
name: ocean-eof-analysis
description: 'Performs EOF analysis on a selected raw variable or feature-derived raw-variable field. Typical
  request or input: Raw variable with region, time range, depth or layer selection, and optional feature-depth
  controls.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_eof_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean EOF Analysis

## Inputs and outputs

- Inputs — Raw variable with region, time range, depth or layer selection, and optional feature-depth controls.
- Outputs — EOF modes, principal components, and variance fractions for a raw field.

## When to choose another workflow

- Use [ocean-derived-eof-analysis](../ocean-derived-eof-analysis/SKILL.md) for EOF of derived diagnostics such as vorticity or speed.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
