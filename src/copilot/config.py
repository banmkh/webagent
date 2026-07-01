"""Environment loading for the co-pilot agent.

Keys: OPENROUTER_API_KEY, COPILOT_MODEL, HOST_API_BASE_URL,
      DEV_VERIFY_CODE, PLAN_TTL_SECONDS, COPILOT_SERVICE_TOKEN, COPILOT_DEV_MODE,
      KNOWLEDGE_DIR, KB_TOP_K, KB_MIN_SCORE, EMBED_MODEL, KB_SOURCE_BASE_URL.
Never log the API key or service_token.
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    openrouter_api_key: str
    model: str
    host_api_base_url: str
    dev_verify_code: str
    plan_ttl_seconds: int
    service_token: str       # Shared-secret bearer for service-to-service auth
    dev_mode: bool           # True = dev/test; False = production enforcement
    # Defaults preserve existing positional/keyword Config(...) call sites in tests.
    knowledge_dir: str = "docs/knowledge"        # Directory of markdown/text docs for the RAG corpus
    kb_top_k: int = 4                            # Retriever top-K
    kb_min_score: float = 0.3                    # Retriever min cosine-score threshold (below → abstain)
    embed_model: str = "BAAI/bge-small-en-v1.5"  # FastEmbedEmbedder model name
    source_base_url: str = ""                    # If set, citations get url = base + chunk.source; empty → no url


def load_config() -> Config:
    dev_mode_raw = os.environ.get("COPILOT_DEV_MODE", "true")
    dev_mode = dev_mode_raw.strip().lower() not in ("false", "0")
    return Config(
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
        model=os.environ.get("COPILOT_MODEL", "openai/gpt-4o-mini"),
        host_api_base_url=os.environ.get("HOST_API_BASE_URL", "http://localhost:8000"),
        dev_verify_code=os.environ.get("DEV_VERIFY_CODE", "000000"),
        plan_ttl_seconds=int(os.environ.get("PLAN_TTL_SECONDS", "900")),
        service_token=os.environ.get("COPILOT_SERVICE_TOKEN", ""),
        dev_mode=dev_mode,
        knowledge_dir=os.environ.get("KNOWLEDGE_DIR", "docs/knowledge"),
        kb_top_k=int(os.environ.get("KB_TOP_K", "4")),
        kb_min_score=float(os.environ.get("KB_MIN_SCORE", "0.3")),
        embed_model=os.environ.get("EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
        source_base_url=os.environ.get("KB_SOURCE_BASE_URL", ""),
    )


def validate_config(cfg: Config) -> None:
    """Raise RuntimeError on insecure / invalid config combinations.

    Fail fast at startup rather than allow misconfigured production deployments
    to silently degrade security guarantees.
    """
    if not cfg.dev_mode:
        if cfg.dev_verify_code == "000000" or len(cfg.dev_verify_code) < 6:
            raise RuntimeError(
                "COPILOT_DEV_MODE=false requires a strong DEV_VERIFY_CODE "
                "(at least 6 characters, not the default '000000'). "
                "Set a strong code or wire a real 2FA verifier before deploying."
            )
