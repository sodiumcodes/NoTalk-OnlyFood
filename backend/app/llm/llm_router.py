
"""
LLM router for Cafe Chatbot.

Responsibilities:
- Load model fallback configuration from YAML.
- Initialize LLM providers.
- Support structured and normal LLM outputs.
- Detect rate limits and token limit errors.
- Automatically switch to the next API key, then to fallback models.
"""

import logging
from pathlib import Path
from typing import Any, Type, TypeVar
import httpx
import yaml
from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, ValidationError
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI
from app.core.config import BASE_DIR, settings, split_api_keys

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


# --------------------------------------------------
# Model configuration
# --------------------------------------------------

def load_model_configs() -> list[dict[str, str]]:
    """
    Load and validate model configurations from YAML.

    Models are attempted in the order specified in the file,
    with the primary provider given priority.
    """

    config_path = Path(settings.LLM_MODELS_CONFIG)

    if not config_path.is_absolute():
        config_path = BASE_DIR / "backend" / config_path

    if not config_path.exists():
        raise FileNotFoundError(
            f"LLM model configuration not found: {config_path}"
        )

    with config_path.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file) or {}

    models = config.get("models")

    if not isinstance(models, list) or not models:
        raise ValueError(
            "LLM configuration must contain a non-empty models list."
        )

    supported_providers = ("groq", "openrouter")

    for index, model_config in enumerate(models):

        if not isinstance(model_config, dict):
            raise ValueError(
                f"Invalid model configuration at index {index}."
            )

        required_fields = ("provider", "model", "api_key_env")

        for field in required_fields:
            if not model_config.get(field):
                raise ValueError(
                    f"Missing '{field}' in model configuration "
                    f"at index {index}."
                )

        provider = model_config["provider"].lower().strip()

        if provider not in supported_providers:
            raise ValueError(
                f"Unsupported LLM provider: {provider}"
            )

        model_config["provider"] = provider

    # Give the configured primary provider priority.
    primary_provider = settings.PRIMARY_LLM_PROVIDER.lower().strip()

    models.sort(
        key=lambda model: model["provider"] != primary_provider
    )

    return models


# --------------------------------------------------
# Model initialization
# --------------------------------------------------

def create_llm(
    model_config: dict[str, Any],
    temperature: float = 0.0,
):
    """
    Initialize an LLM using the configured provider and model.

    "api_key_index" picks one key when the variable holds several.
    """

    provider = model_config["provider"]
    model_name = model_config["model"].strip()
    api_key_name = model_config["api_key_env"]

    api_keys = split_api_keys(getattr(settings, api_key_name, None))

    if not api_keys:
        raise ValueError(
            f"{api_key_name} is not configured."
        )

    api_key = api_keys[model_config.get("api_key_index", 0)]

    timeout_seconds = settings.LLM_TIMEOUT_SECONDS

    if provider == "groq":

        return ChatGroq(
            model=model_name,
            api_key=api_key,
            temperature=temperature,
            timeout=timeout_seconds,
            max_retries=0,
        )

    elif provider == "openrouter":

        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            base_url=settings.OPENROUTER_BASE_URL,
            temperature=temperature,
            timeout=timeout_seconds,
            max_retries=0,
        )

    raise ValueError(
        f"Unsupported LLM provider: {provider}"
    )


# --------------------------------------------------
# Error detection
# --------------------------------------------------

def is_rate_limit_or_token_error(exception: Exception) -> bool:
    """
    Check whether an exception is related to rate limits,
    quota limits, or token window exhaustion.
    """

    message = str(exception).lower()

    keywords = [
        "rate limit",
        "ratelimit",
        "429",
        "quota",
        "token limit",
        "tokens per minute",
        "tpm",
        "rpm",
        "context length",
        "context window",
        "maximum context",
        "insufficient_quota",
        "resource has been exhausted",
        "overloaded",
    ]

    return any(
        keyword in message
        for keyword in keywords
    )


def is_retryable_llm_error(exception: Exception) -> bool:
    """Return True for transient LLM failures (timeouts, connection errors, 429, 5xx)."""
    if is_rate_limit_or_token_error(exception):
        return True
    if isinstance(exception, (TimeoutError, ConnectionError, httpx.TimeoutException, httpx.TransportError)):
        return True
    status_code = getattr(exception, "status_code", None)
    if isinstance(status_code, int) and (status_code == 429 or 500 <= status_code < 600):
        return True
    message = str(exception).lower()
    transient_keywords = (
        "timed out",
        "timeout",
        "connection error",
        "connection refused",
        "service unavailable",
        "bad gateway",
        "internal server error",
        "502",
        "503",
        "504",
    )
    return any(kw in message for kw in transient_keywords)


def is_unusable_answer_error(exception: Exception) -> bool:
    """Return True when the model answered, but not in the requested structure. Another model may manage it."""
    if isinstance(exception, (OutputParserException, ValidationError)):
        return True
    # Groq checks the structure itself and answers 400 with this code.
    return "tool_use_failed" in str(exception)


def is_api_key_error(exception: Exception) -> bool:
    """Return True when another API key could work: this one is limited, out of credit or rejected."""
    status_code = getattr(exception, "status_code", None)
    if isinstance(status_code, int):
        return status_code in (401, 402, 403, 429)
    message = str(exception).lower()
    return any(kw in message for kw in ("429", "rate limit", "ratelimit", "quota"))


# --------------------------------------------------
# LLM execution router
# --------------------------------------------------

def _log_fallback(from_model: str, to_model: str | None, reason: str) -> None:
    # Record model fallback without persisting user messages or secrets
    try:
        from app.database.connection import SessionLocal
        from app.database.models.llm_log import LLMFallbackLog

        with SessionLocal() as db:
            log_record = LLMFallbackLog(
                from_model=from_model,
                to_model=to_model,
                reason=reason[:255] if reason else "Rate/token limit error",
            )
            db.add(log_record)
            db.commit()
    except Exception as err:
        logger.warning(f"Could not write LLM fallback log: {err}")


class LLMRouter:
    """
    Handles LLM execution with automatic API key and model fallback.

    Supports:
    - Normal text generation.
    - Pydantic structured output.
    - Multiple providers and models.
    """

    def __init__(
        self,
        temperature: float = 0.0,
        structured_schema: Type[T] | None = None,
        model_configs: list[dict[str, str]] | None = None,
        structured_output_kwargs: dict[str, Any] | None = None,
    ) -> None:

        self.temperature = temperature
        self.structured_schema = structured_schema

        self.model_configs = (
            model_configs
            if model_configs is not None
            else load_model_configs()
        )

        self.structured_output_kwargs = (
            structured_output_kwargs or {}
        )

        # Clients are built once per model and API key and reused across calls.
        self._clients: dict[tuple[int, int], Any] = {}
        # The key that last worked for each model; the next call starts there.
        self._current_key: dict[int, int] = {}

    def _client(self, index: int, model_config: dict[str, str], key_index: int) -> Any:
        if (index, key_index) not in self._clients:
            llm = create_llm(
                model_config={**model_config, "api_key_index": key_index},
                temperature=self.temperature,
            )
            if self.structured_schema is not None:
                llm = llm.with_structured_output(self.structured_schema, **self.structured_output_kwargs)
            self._clients[index, key_index] = llm
        return self._clients[index, key_index]

    def _call_model(self, index: int, model_config: dict[str, str], messages: Any, config: Any, **kwargs: Any) -> Any:
        """Call one model, moving to its next API key when a key is limited or rejected."""
        key_count = len(split_api_keys(getattr(settings, model_config["api_key_env"], None))) or 1
        start = self._current_key.get(index, 0)
        limit_error = None

        for attempt in range(key_count):
            key_index = (start + attempt) % key_count
            try:
                result = self._client(index, model_config, key_index).invoke(messages, config=config, **kwargs)
                self._current_key[index] = key_index
                return result
            except Exception as exc:
                if not is_api_key_error(exc):
                    raise
                if is_retryable_llm_error(exc):
                    limit_error = exc
                if attempt + 1 == key_count:
                    # A limited key means the next model is worth trying, even if this last key was rejected.
                    raise limit_error or exc
                logger.warning(
                    f"{model_config['api_key_env']} key {key_index + 1} of {key_count} failed for "
                    f"{model_config['model']} ({type(exc).__name__}). Trying the next key."
                )

    # ----------------------------------------------
    # Structured output
    # ----------------------------------------------

    def with_structured_output(
        self,
        schema: Type[T],
        **kwargs: Any,
    ) -> "LLMRouter":
        """
        Return a router configured for Pydantic structured output.

        Keeps fallback functionality when structured output is used.
        """

        return LLMRouter(
            temperature=self.temperature,
            structured_schema=schema,
            model_configs=self.model_configs,
            structured_output_kwargs=kwargs,
        )

    # ----------------------------------------------
    # LLM invocation
    # ----------------------------------------------

    def invoke(
        self,
        messages: Any,
        config: Any = None,
        **kwargs: Any,
    ) -> Any:
        """
        Execute an LLM request using the configured fallback order.

        Each model is tried with all its API keys before the next model is attempted.
        """

        last_error = None

        for index, model_config in enumerate(self.model_configs):

            provider = model_config["provider"]

            try:
                model_name = model_config["model"]

                logger.info(
                    f"Trying LLM: {provider} / {model_name}"
                )

                # Execute the request.
                result = self._call_model(index, model_config, messages, config, **kwargs)

                # Validate the structured response.
                if self.structured_schema is not None:

                    if result is None:
                        raise OutputParserException(
                            f"{provider} returned an empty response."
                        )

                    if not isinstance(
                        result,
                        self.structured_schema,
                    ):
                        result = self.structured_schema.model_validate(
                            result
                        )

                logger.info(
                    f"LLM request successful: {provider} / {model_name}"
                )

                return result

            except Exception as exc:

                last_error = exc

                is_retryable = is_retryable_llm_error(exc)

                logger.warning(
                    f"LLM failed: {provider}. "
                    f"Model: {model_config['model']}. "
                    f"Retryable: {is_retryable}. "
                    f"Error: {exc}"
                )

                # A badly formed answer is worth one try on the next model, if there is one.
                has_next_model = index + 1 < len(self.model_configs)
                use_next_model = is_retryable or (has_next_model and is_unusable_answer_error(exc))

                # Stop immediately if another model would not help (e.g. auth or invalid request).
                if not use_next_model:
                    raise

                logger.info("Switching to the next configured LLM model.")

                next_model = (
                    self.model_configs[index + 1]["model"]
                    if index + 1 < len(self.model_configs)
                    else None
                )
                _log_fallback(
                    from_model=model_config["model"],
                    to_model=next_model,
                    reason=type(exc).__name__,
                )

                continue

        raise RuntimeError(
            "All configured LLM models failed. "
            f"Last error: {last_error}"
        ) from last_error


# --------------------------------------------------
# Router factory
# --------------------------------------------------

def get_llm(
    temperature: float = settings.LLM_TEMPERATURE,
) -> LLMRouter:
    """
    Create and return an LLM router.

    The actual provider is initialized when invoke() is called.
    """

    return LLMRouter(
        temperature=temperature,
    )
