---
name: ocean-derived-eof-analysis
description: 'Computes a derived diagnostic field and performs EOF analysis on that diagnostic. Typical request
  or input: Derived diagnostic request such as vorticity, speed, buoyancy frequency, shear, strain, or Rossby
  number with region, time, and depth selection.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_eof_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived EOF Analysis

## Inputs and outputs

- Inputs — Derived diagnostic request such as vorticity, speed, buoyancy frequency, shear, strain, or Rossby number with region, time, and depth selection.
- Outputs — EOF modes, principal components, and variance fractions for a derived diagnostic field.

## When to choose another workflow

- Use [ocean-eof-analysis](../ocean-eof-analysis/SKILL.md) for EOF of a raw variable.
- Use transport_analysis for streamfunction or transport EOF requests.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
