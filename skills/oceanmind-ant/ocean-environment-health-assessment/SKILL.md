---
name: ocean-environment-health-assessment
description: 'Selects relevant ocean diagnostics and explains the strength and limits of environmental-health
  evidence. Typical request or input: Environmental health, suitability, risk, or management question that
  may need one or more indicators.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_environment_health_assessment
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Environment Health Assessment

## Inputs and outputs

- Inputs — Environmental health, suitability, risk, or management question that may need one or more indicators.
- Outputs — An assessment grounded in the requested diagnostics, with missing evidence stated explicitly.

## When to choose another workflow

- Use a specific analysis skill directly for a single requested map, time series, or event detection.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
