"""CopilotState TypedDict — shared across all graph nodes."""

from typing import Any, TypedDict


class CopilotState(TypedDict, total=False):
    # User message
    message: str

    # Host application context (session_ref, user_ref, page_url)
    host_context: dict[str, str]

    # Auth (from a VERIFIED host-signed JWT — never from host_context). A guest
    # (authenticated=False) is limited to the question/docs path; actions refuse.
    authenticated: bool
    auth_user_ref: str
    auth_roles: list[str]

    # The raw verified user JWT, forwarded on host API calls so the host sees the
    # real user (execute_node → adapter Authorization header). SECRET + EPHEMERAL:
    # set only for the in-memory request; the graph has no checkpointer so it is
    # never persisted, and it is deliberately kept OUT of host_context (which is
    # logged) — never add it to logs or the persisted plan.
    auth_bearer: str

    # Prior conversation turns, client-supplied and server-sanitized (role in
    # {'user','assistant'}, control-chars stripped, per-turn clamped, last-N kept).
    # EPHEMERAL + request-only, exactly like auth_bearer: injected into the in-memory
    # state at the app seam, read by classify/generate to resolve referents, and NEVER
    # merged into host_context (logged), the persisted plan, or any log line.
    history: list[dict[str, str]]

    # Per-request tool catalog (host_delegated): when the host sends `tools`, this is
    # {name: Action} built from its specs and the ONLY catalog this request may use
    # (classify prompt, plan, guard, execute, respond). None → static registry.
    # `tool_specs` keeps the raw host specs so the chosen one is snapshotted on the
    # persisted plan (confirm/revise re-derive from it). Request-scoped, never logged.
    tools: dict[str, Any] | None
    tool_specs: dict[str, dict[str, Any]]

    # Slice B tool chaining: outputs of tools the HOST already executed for this same
    # message, sanitized at the app seam (chain.sanitize_tool_results). EPHEMERAL and
    # request-only exactly like history: read by classify (labeled context note) and
    # plan_node ($result refs), NEVER merged into host_context, the persisted plan
    # (only resolved arg values land there), or any log line.
    tool_results: list[dict[str, Any]]

    # Slice B: classify judged the user's message to have further steps after the
    # action it just picked. Surfaced on the execute descriptor as "chain": true so
    # the host loop calls back with tool_results. Advisory — the host caps the loop.
    chain: bool

    # DOM-agent (ui_agent.py): the parsed page snapshot for THIS request and the frozen per-step
    # Action plan_node bound to it. EPHEMERAL + request-only like history: untrusted page data,
    # NEVER merged into host_context, the persisted plan, or any log line.
    dom_snapshot: dict[str, Any] | None
    # Origin policy of THIS caller (ui_origin.OriginPolicy; None = embedded legacy rule). EPHEMERAL +
    # request-only like auth_bearer: drives guide scoping and the extension S3 rule, never logged.
    ui_policy: Any
    ui_action: Any
    # Trusted summary of the previous UI step of this loop ({tool, fingerprints, args}), read from
    # the stored plan (never from the client) so plan_node can refuse an identical repeat.
    # EPHEMERAL, never logged.
    ui_last_step: dict[str, Any] | None
    # Extension (v2): {tool, route, controls} of every earlier successful step of this loop, from
    # the stored plans, for the A→B→A cycle check. EPHEMERAL, never logged.
    ui_prior_steps: list[dict[str, Any]]
    # Extension (v2): a repeat/cycle stop answers from the current page instead of a fixed line;
    # ui_stop_text is that fixed line, kept as the fallback when the page answer abstains.
    ui_page_answer: bool
    ui_stop_text: str
    # Extension (v2): one in-request retry after a model mistake (plan._retry_after_mistake).
    # ui_retry_hint is server text (the model's tried option is the only quoted part, capped).
    ui_retry_hint: str
    ui_retry: bool
    ui_retried: bool
    # Extension (v2): the page did not (fully) answer a question, so ONE in-request pass asks for a
    # step toward the answer (nodes/explore.py). ui_found / ui_found_citations = what it did answer.
    ui_explore: bool
    ui_found: str
    ui_explore_answer: str
    ui_found_citations: list[dict[str, str]]
    # Extension (v2): keywords in the page's language for one page re-read (STATUS_REREAD).
    read_query: str

    # Standalone retrieval query for a follow-up ("its price" → "the price of <game>"),
    # emitted by classify (LLM standalone_query or deterministic fallback) and read by
    # retrieve. EPHEMERAL / request-only. Empty → retrieve falls back to `message`.
    retrieval_query: str

    # Request tracing
    correlation_id: str

    # Classify node output
    category: str   # "action" | "question" | "capabilities" | "outlier" | "greeting" | "done"
    action_name: str
    action_args: dict[str, Any]

    # Plan built by plan node (never dispatched here; dispatched at execute)
    # Contains: action_name, action_args, sensitivity, method, path, body, consequences, adapter
    plan: dict[str, Any] | None

    # Guard decision (serialized GuardDecision fields)
    guard_decision: dict[str, Any] | None

    # Execute result (serialized ExecutionResult)
    result: dict[str, Any] | None

    # host_delegated execute descriptor (status == "execute"): the validated
    # (tool_name, args) pair the HOST backend executes in-process. Set by
    # execute_node instead of dispatching; plan_id is stamped at the app seam.
    tool_name: str
    tool_args: dict[str, Any]

    # Status set along the path
    status: str

    # For needs_clarification path
    question: str

    # For answered path
    answer: str

    # Retrieve node output: serialized [{source, title, score, text}, ...]
    rag_results: list[dict[str, Any]]

    # Citations surfaced to the client: [{source, title}, ...] (relative source only)
    citations: list[dict[str, str]]

    # Answer planner (PR5′, extension + Page Model v2 only). EPHEMERAL, never logged or persisted:
    # answer_plan = the classify call's plan (untrusted until answer_plan_node validates it);
    # context_kind = "page" when rag_results hold mixed page/KB evidence with ids ([sN] [fN] [sel] [kN]).
    answer_plan: dict[str, Any]
    context_kind: str

    # For refused/blocked paths
    refusal_code: str

    # Final assembled result (populated by respond node, stored as dict for LangGraph)
    agent_result_dict: dict[str, Any]

    # Critic loop (evaluate/manager nodes). INTERNAL ONLY — never serialized into
    # agent_result_dict / AgentResult; respond_node does not read these keys.
    eval: dict[str, Any]
    eval_attempts: int
    eval_decision: str
