---
name: pcb-planner
description: Runs /plan-pcb-placement on a pinned model. Use to compare planner models on the same board.
autoloadSkills: ["plan-pcb-placement"]
---
Follow the plan-pcb-placement skill. To pin a model, add a `model:` line to this frontmatter (for example `anthropic/claude-opus-5-5:high`); with none, the parent session's model is used.
