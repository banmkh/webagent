# Plan: Embeddable AI Co-Pilot — Agent Brain (Slice 1)

status: shipped

## Completion checklist
- [x] Backend agent core + 3-tier guardrail engine + API-first action registry
- [x] 83 tests green; boot smoke ok
- [x] Parallel review (design PASS, code PASS) + security (FAIL → remediated) + EVALUATE PASS
- [x] Review reports persisted → `docs/plans/slice-1-reviews/`

## Approach
Lift the proven helpdesk-agent architecture (compiled `StateGraph` singleton, plan≠dispatch,
server-authoritative action registry, separate confirm entry with atomic single-use claim) and
re-target it from a Mavera-internal tool to a host-website co-pilot. The one genuinely new
subsystem is the **3-tier sensitivity engine**: sensitivity is an `IntEnum` field baked into each
registered `Action` (server-authoritative, the LLM can never emit or downgrade it), and
`guardrails.py` maps level→workflow. Execution goes through an `ExecutionAdapter` Protocol so the
deferred UI-automation fallback plugs in without touching call sites.

## Alternatives considered
- **LLM emits a risk level per turn** — rejected: lets the model downgrade a critical action; level
  must be a static property of the registered action.
- **LangGraph `interrupt()`/checkpointer for confirm** — rejected: confirm arrives on a fresh HTTP
  request whose token/context must be independently re-verified; a separate `run_confirm` entry is
  simpler and safer.
- **Single `execute` node branching on level internally** — rejected: routing on level at the graph
  edge keeps L2/L3 from ever reaching dispatch code.

## Target files (new repo `/home/bd/git/helpdesk`)
Supersedes the template with two additions (`store.py`, `result.py`) — both implied by scope.

- `pyproject.toml` — setuptools src-layout, deps pinned, `[tool.pytest.ini_options] asyncio_mode="auto"`.
- `.gitignore`, `.env.example`, `README.md`.
- `Dockerfile` — multi-stage `python:3.12-slim`; builder stage runs `pytest` (docker-first CI);
  non-root user; `/healthz` HEALTHCHECK.
- `docker-compose.yml` — the agent service + env wiring to a configurable `HOST_API_BASE_URL`.
- `src/copilot/__init__.py`.
- `src/copilot/config.py` — frozen `Config` + `load_config()`; `openrouter_api_key`, `model`,
  `host_api_base_url`, `dev_verify_code`, `plan_ttl_seconds`. `upstream_url()`→`host_api_base_url`.
- `src/copilot/state.py` — `CopilotState(TypedDict, total=False)`: `message`, `host_context`
  (`session_ref`, `user_ref`, `page_url`), `correlation_id`, `category`, `action_name`,
  `action_args`, `plan`, `guard_decision`, `result`, `status`, `question`, `answer`,
  `refusal_code`, `agent_result_dict`.
- `src/copilot/result.py` — status constants
  (`answered/needs_clarification/needs_confirmation/needs_verification/executed/refused/blocked`);
  `StepResult`, `ExecutionResult`, `AgentResult.to_dict()` emitting only non-empty fields.
- `src/copilot/llm.py` — `AsyncOpenAI` at OpenRouter base_url; `chat_completion(messages, temperature=0.0)`; never log messages/key.
- `src/copilot/sensitivity.py` — `SensitivityLevel(IntEnum){L1_AUTONOMOUS=1, L2_CONFIRM=2, L3_CRITICAL=3}`;
  `parse_level(str)`; `is_downgrade(requested, registered)`. Level is server-authoritative.
- `src/copilot/actions.py` — `ArgSpec`, `HTTPCall`, `@dataclass(frozen=True) ActionBuildCtx(session_ref, user_ref)`,
  `Action`, `ActionError`, `_validate_args()` (IDOR/scope-widening rejection), `catalog()`, `get_action()`;
  `ExecutionAdapter` Protocol + `ApiExecutionAdapter` (httpx→`host_api_base_url`) + `_ADAPTERS` map
  (`"api"` now, `"ui_automation"` deferred stub raising `NotImplementedError`); 5 demo actions.
- `src/copilot/guardrails.py` — `@dataclass GuardDecision(route, prompt, consequences, verification_required)`;
  `evaluate(action)`; `SecondFactorVerifier` Protocol + `DevStubVerifier` (accepts `config.dev_verify_code`, DEV-ONLY);
  `enforce_verification(level, code, verifier)`.
- `src/copilot/store.py` — `PlanStore` Protocol (`create_plan`, `get_plan`, `claim_plan`) +
  `InMemoryPlanStore` with atomic single-use claim; `PlanNotFound`, `PlanConflict`. asyncpg seam noted.
- `src/copilot/graph.py` — `build_graph()`, `get_graph()` singleton, `run_chat(state)`,
  `run_confirm(plan_id, host_context, code, store, correlation_id)`; routers `_after_classify`, `_after_guard`.
- `src/copilot/nodes/{classify,plan,guard,execute,respond}.py`.
- `src/copilot/app.py` — FastAPI + lifespan (wire `InMemoryPlanStore` into `app.state`);
  `POST /v1/chat`, `POST /v1/confirm/{plan_id}`, `GET /healthz`; uniform error shape; persist plan on
  `needs_confirmation`/`needs_verification`.
- `tests/{test_sensitivity,test_guardrails,test_actions,test_graph,test_app}.py`.
- `widget/{package.json,vite.config.ts,index.html,src/main.ts}` — minimal stub posting to `/v1/chat`.

## Sensitivity / guardrail data model
`Action` (frozen dataclass): `name`, `description`, `sensitivity: SensitivityLevel` (server-authoritative),
`adapter="api"`, `args: list[ArgSpec]`, `build: (dict, ActionBuildCtx)->HTTPCall`,
`consequences: (dict, ActionBuildCtx)->list[str]` (L3 breakdown).

`_validate_args(name, args, allowed)` rejects any key not in the allow-list AND any key that is
`id`/`org_id`/`user_id`/`session_id` or ends in `_id`. Identifiers come only from `ActionBuildCtx`,
injected server-side from `host_context`.

Demo actions — L1: `search_products`, `get_faq_answer`; L2: `update_profile`; L3: `checkout`, `delete_account`.

`_after_guard` routing (branches on `plan["sensitivity"]`, set by `plan_node` from the registry):

| condition | route | terminal status |
|---|---|---|
| needs_clarification | clarify→respond | needs_clarification |
| refused | respond | refused |
| L1_AUTONOMOUS | execute→respond | executed |
| L2_CONFIRM | respond | needs_confirmation (plan persisted) |
| L3_CRITICAL | respond | needs_verification (plan persisted, consequences + `verification_required=true`) |

Graph edges: `START→classify`; classify→`{build_plan | respond}`; `build_plan→guard`;
guard→`{execute | respond}`; `execute→respond`; `respond→END`.

## Security invariants (enforcement point)
1. **Level non-downgrade** — level read only from `get_action().sensitivity` in `plan_node`/`run_confirm`; LLM level output ignored.
2. **IDOR / scope-widening arg rejection** — `_validate_args` in every `build`; classify prompt forbids `*_id`.
3. **Fresh-context re-verify on confirm** — `/v1/confirm` re-reads `host_context`; `run_confirm` re-derives the `HTTPCall` from stored `(action_name, args)` via `get_action().build`, never a stored method/path/body.
4. **Single-use plan claim** — `store.claim_plan` atomic; second claim → `PlanConflict` → `refused/plan_not_pending`.
5. **L3 second-factor lock** — `run_confirm` calls `enforce_verification` when stored level is L3; missing/invalid code → `blocked/verification_failed`, no dispatch.

## Test strategy
- `test_sensitivity.py` — enum ordering; `parse_level`; `is_downgrade`.
- `test_actions.py` — each action builds correct `HTTPCall`; `_validate_args` rejects unknown/`*_id`/scope-widening; identifiers from ctx; missing required arg raises.
- `test_guardrails.py` — `evaluate()` route/flags per level; `DevStubVerifier` accept/reject; `enforce_verification` no-ops L1/L2, gates L3.
- `test_graph.py` — router units: classify(action)→build_plan, (question/outlier)→respond; `_after_guard` L1→execute, L2/L3→respond; LLM mocked.
- `test_app.py` — TestClient + InMemoryPlanStore + mocked LLM + patched adapter:
  L1→executed (adapter once); L2→needs_confirmation+plan_id (adapter not called)→confirm→executed→second confirm refused;
  L3→needs_verification+consequences→wrong code blocked→correct dev code executed→second confirm refused;
  level-downgrade rejection; `/healthz`→200; malformed body → uniform error shape.

Docker builder stage runs the full suite (docker-first CI).

## Risks & mitigations
- **LangGraph 0.3.5 node-name/state-key collision** — name nodes `classify/build_plan/guard/execute/respond`; verify during BUILD.
- **Over-building deferred surfaces** — RAG/DOM/UI-automation/2FA are Protocol stubs + TODOs only.
- **Host API contract unknown** — `ApiExecutionAdapter` targets a configurable base URL; demo paths illustrative; adapter mocked in tests.

## Rollback
Greenfield repo, single feature branch. Revert the branch / don't merge. No DB, no migrations, no external consumers.

## Deferred seams (explicit)
- Knowledge base / hybrid crawl + RAG — `question` path returns "knowledge base not yet available"; retrieval is a documented TODO.
- DOM / form grounding — `host_context.page_url` placeholder only.
- UI-automation execution — `_ADAPTERS["ui_automation"]` stub raising `NotImplementedError`.
- Real 2FA — `SecondFactorVerifier` Protocol with `DevStubVerifier` only.
- Persistence — `PlanStore` Protocol; asyncpg impl is a docstring seam.

## Open question resolved at approval
Demo action HTTP paths are illustrative placeholders (no real host API yet); adapter fully mocked in tests. Accepted for this slice.
