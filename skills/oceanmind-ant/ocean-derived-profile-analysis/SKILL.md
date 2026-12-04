---
name: ocean-derived-profile-analysis
description: 'Computes a derived diagnostic field and extracts a vertical profile. Typical request or input:
  Derived diagnostic source variables with point or region selection, time range, and vertical profile request.'
compatibility: Workflow examples require the OceanMind tool runtime and a configured ocean dataset. Other hosts
  need equivalent tools and matching data contracts.
metadata:
  upstream-id: ocean_derived_profile_analysis
  upstream-revision: 21517d0f8ab1e93b621308c17a847dd6885f9f70
---

# Ocean Derived Vertical Profile Analysis

## Inputs and outputs

- Inputs — Derived diagnostic source variables with point or region selection, time range, and vertical profile request.
- Outputs — Vertical profile of a derived diagnostic field.

## When to choose another workflow

- Use [ocean-profile-analysis](../ocean-profile-analysis/SKILL.md) for raw-variable profiles.
- Use derived_hovmoller when the user asks for time-depth diagrams.

## Execution

Read the [OceanMind workflow](references/workflow.md) for tool calls, branch conditions, and output details.
Bind the workflow's inputs to the available dataset and the requested scope. Check each tool and its argument contract before running the relevant stages.

## Related skills

- [ocean-masking-workflow](../ocean-masking-workflow/SKILL.md)
