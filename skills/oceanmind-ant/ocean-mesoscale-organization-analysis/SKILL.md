---
name: ocean-mesoscale-organization-analysis
description: 'Diagnoses whether tracer patterns are organized by fronts, eddies, or background flow. Typical
  request or input: Tracer or event hotspot pattern plus velocity or mesoscale context fields over a region
  and time range.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_mesoscale_organization_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Mesoscale Organization Analysis

## Inputs and outputs

- Inputs — Tracer or event hotspot pattern plus velocity or mesoscale context fields over a region and time range.
- Outputs — Mesoscale organization evidence describing fronts, eddies, and flow-structure context.

## When to choose another workflow

- Use front_detection, eddy_detection, or spatial diagnostics when only one structure diagnostic is requested.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
