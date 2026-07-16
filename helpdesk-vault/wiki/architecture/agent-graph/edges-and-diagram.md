---
type: architecture
tags: [langgraph, edges, mermaid, diagram]
updated: 2026-07-16
status: current
sources: ["src/copilot/graph.py"]
---

# Edges and diagram

Direct and conditional edges (`src/copilot/graph.py:118`):

```
START            → classify
classify         → (router _after_classify)  → build_plan | retrieve | respond
build_plan       → guard
guard            → (router _after_guard)      → execute | respond
execute          → respond
retrieve         → (router _after_retrieve)   → generate | respond
generate         → (router _after_generate)   → evaluate | respond
evaluate         → manager
manager          → (router _after_manager)    → generate | respond
respond          → END
```

```mermaid
flowchart TD
    START([START]) --> classify
    classify -->|action| build_plan
    classify -->|question| retrieve
    classify -->|outlier| respond
    build_plan --> guard
    guard -->|route==execute| execute
    guard -->|confirm / verify / terminal| respond
    execute --> respond
    retrieve -->|already abstained| respond
    retrieve -->|has results| generate
    generate -->|eval disabled or strong score| respond
    generate -->|needs critic| evaluate
    evaluate --> manager
    manager -->|regenerate| generate
    manager -->|send / abstain| respond
    respond --> END([END])
```

← Back to [[wiki/architecture/agent-graph]]
