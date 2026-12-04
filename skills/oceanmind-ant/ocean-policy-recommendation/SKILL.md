---
name: ocean-policy-recommendation
description: 'Turns completed ocean diagnostics into recommendations whose specificity matches their evidence.
  Typical request or input: A management or policy question with completed analysis, or a request to identify
  what evidence is missing.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_policy_recommendation
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Policy Recommendation

## Inputs and outputs

- Inputs — A management or policy question with completed analysis, or a request to identify what evidence is missing.
- Outputs — Actions, monitoring priorities, and explicit evidence limits for the requested region and objective.

## When to choose another workflow

- Use an analysis skill first when the user requests a new map, event detection, trend, or other computation.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-environment-health-assessment](../ocean-environment-health-assessment/SKILL.md)
- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
