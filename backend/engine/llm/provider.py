"""Optional LLM provider abstraction.

Ported from the previous FastAPI build's `app/llm/provider.py`. Only the
configuration source changed — `from app.core.config import settings` (a
pydantic-settings object) becomes `from django.conf import settings` (Django's
settings module), and `settings.LLM_PROVIDER` is a plain lowercase string
(`"local"` / `"anthropic"` / `"openai"` / `"gemini"`) rather than a pydantic
enum member, since that's how it's declared in `config/settings.py`. Every
other line — the template-first design rationale, the reason-code templates,
the strict rephrase-only system prompt, the fallback-to-local behaviour — is
unchanged.

**The platform is fully functional with no LLM at all.** The default
provider is `LocalTemplateProvider`, which composes Persian explanations from
the recommendation engine's own reason codes using deterministic templates.
It needs no model, no network and no API key, and it is the provider the
system is designed around — commercial models are an enhancement layer,
never a dependency.

Why templates are the *right* default here rather than a stopgap:

* **Faithfulness.** An explanation must state only what the engine actually
  computed. A template driven by reason codes cannot claim a course "fits
  your schedule" when duration is unknown; a generative model easily can,
  and on this catalogue — where most durations are missing — it would.
* **Determinism.** The same profile yields the same explanation, so the
  stored `explanation_fa` stays consistent with the `reason_codes` beside it.
* **Latency and cost.** No inference in the request path.

When an optional provider *is* configured, it is used only to *rephrase*
reasons the engine already established, and any failure falls back to the
local provider rather than degrading the response.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any

import structlog
from django.conf import settings as django_settings

from engine.nlp.persian import to_persian_digits

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class ExplanationRequest:
    """Input for generating a recommendation explanation.

    Carries only what the engine derived. There is deliberately no free-form
    prompt field: a provider may rephrase these facts, never introduce new ones.
    """

    course_title: str
    #: Reason codes with their details, as produced by `engine/recommender/rules.py`.
    reasons: list[dict[str, Any]]
    match_percent: int
    profile_summary: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ExplanationResult:
    """A generated explanation and its provenance."""

    #: Persian bullet lines, each a complete claim the engine can support.
    bullets: list[str]
    #: Optional one-line summary sentence.
    summary: str | None = None
    #: `"local"` or the provider name, persisted for auditability.
    source: str = "local"


class LLMProvider(abc.ABC):
    """Contract for an explanation backend."""

    name: str = "abstract"

    @abc.abstractmethod
    async def explain(self, request: ExplanationRequest) -> ExplanationResult:
        """Produce a Persian explanation for one recommendation."""

    async def health(self) -> bool:
        """Whether the provider is usable. Cheap; called by the health endpoint."""
        return True

    async def aclose(self) -> None:
        """Release any resources held by the provider."""


# ------------------------------------------------------- Persian explanations

# Persian sentence templates, keyed by reason code. Format placeholders are
# filled from each reason's `detail` payload.
#
# This is the one place in the backend that holds user-facing Persian text,
# and it exists because explanation phrasing is tightly coupled to the
# scoring codes that produce it. The frontend holds an equivalent dictionary
# for client-side rendering.
REASON_TEMPLATES_FA: dict[str, str] = {
    "level_match": "با سطح فعلی شما ({level_fa}) سازگار است.",
    "level_stretch": "یک پله بالاتر از سطح فعلی شماست و به رشد شما کمک می‌کند.",
    "level_too_advanced": "سطح این دوره از سطح فعلی شما بالاتر است.",
    "budget_fit": "در بودجه شما قرار می‌گیرد.",
    "budget_comfortable": "با فاصله‌ای مناسب در بودجه شما قرار می‌گیرد.",
    "budget_over": "قیمت این دوره از بودجه اعلامی شما بیشتر است.",
    "interest_match": "با حوزه‌های مورد علاقه شما همخوانی دارد.",
    "wanted_skill": "همان چیزی است که خودتان نوشته‌اید.",
    "good_start": "نقطه شروع خوبی است و دوره‌های دیگر این حوزه روی آن بنا می‌شوند.",
    "needs_foundation": "بهتر است پیش از آن {skills_fa} را بلد باشید.",
    "no_prerequisites": "پیش‌نیاز خاصی ندارد و از پایه شروع می‌شود.",
    "delivery_match": "شیوه برگزاری آن با درخواست شما هم‌خوانی دارد.",
    "certificate_offered": "گواهی پایان دوره ارائه می‌دهد که برای هدف شما اهمیت دارد.",
    "certificate_missing": "این دوره گواهی پایان ارائه نمی‌دهد، در حالی که این موضوع برایتان مهم است.",
    "popular_choice": "یکی از پرطرفدارترین دوره‌های این حوزه است.",
    "on_sale": "در حال حاضر {discount_percent} درصد تخفیف دارد.",
    "time_fit": "با زمان هفتگی که در اختیار دارید سازگار است.",
    "semantic_similarity": "محتوای آن به آنچه دنبال می‌کنید نزدیک است.",
    "low_confidence": "تطابق این دوره با پاسخ‌های شما به‌اندازه موارد بالاتر قوی نیست، اما نزدیک‌ترین گزینه بعدی است.",
}

#: Persian labels for enum values interpolated into templates.
DIFFICULTY_LABELS_FA: dict[str, str] = {
    "none": "بدون تجربه",
    "beginner": "مبتدی",
    "intermediate": "متوسط",
    "advanced": "پیشرفته",
}

DELIVERY_LABELS_FA: dict[str, str] = {
    "in_person": "حضوری",
    "online": "آنلاین",
    "hybrid": "ترکیبی",
    "unknown": "اعلام‌نشده",
}


def render_reason_fa(code: str, detail: dict[str, Any]) -> str | None:
    """Render one reason code as a Persian sentence.

    Returns `None` for an unknown code so a new code added to the engine
    shows nothing rather than a broken placeholder.
    """
    template = REASON_TEMPLATES_FA.get(code)
    if template is None:
        return None

    values = dict(detail)
    # Translate enum values into Persian labels for display.
    if "level" in values:
        values["level_fa"] = DIFFICULTY_LABELS_FA.get(
            str(values["level"]), str(values["level"])
        )
    if "mode" in values:
        values["mode_fa"] = DELIVERY_LABELS_FA.get(str(values["mode"]), str(values["mode"]))

    try:
        return template.format(**values)
    except (KeyError, IndexError):
        # A detail payload missing an expected key must not break the
        # response; fall back to the template's static prefix.
        logger.warning("explanation.template_error", code=code, detail=detail)
        return template.split("{")[0].strip() or None


class LocalTemplateProvider(LLMProvider):
    """Deterministic, offline explanation builder. The default provider."""

    name = "local"

    #: Positive bullets shown per card, and caveats appended after them.
    MAX_POSITIVES = 5
    MAX_CAVEATS = 2

    async def explain(self, request: ExplanationRequest) -> ExplanationResult:
        positives: list[tuple[float, str]] = []
        caveats: list[str] = []

        for reason in request.reasons:
            sentence = render_reason_fa(
                str(reason.get("code", "")), reason.get("detail") or {}
            )
            if sentence is None:
                continue
            if reason.get("polarity") == "negative":
                caveats.append(sentence)
            else:
                positives.append((float(reason.get("weight", 0.0)), sentence))

        # Strongest justification leads. Sorting on the weight captured
        # alongside each sentence keeps the pairing correct regardless of
        # input order.
        positives.sort(key=lambda pair: pair[0], reverse=True)
        bullets = [sentence for _, sentence in positives[: self.MAX_POSITIVES]]
        bullets.extend(caveats[: self.MAX_CAVEATS])

        summary = None
        if request.match_percent:
            percent = to_persian_digits(str(request.match_percent))
            # A relative score within this result list, not a probability, so
            # it is not worded as a percentage of fit.
            summary = f"امتیاز تناسب این دوره در میان پیشنهادهای شما {percent} از ۱۰۰ است."

        return ExplanationResult(bullets=bullets, summary=summary, source=self.name)


class _HTTPChatProvider(LLMProvider):
    """Shared implementation for commercial chat-completion providers.

    Subclasses supply the endpoint, headers and payload shape. All of them
    are constrained to *rephrasing* the supplied reasons: the system prompt
    forbids introducing facts, and a response that yields no usable lines is
    discarded in favour of the local provider.
    """

    endpoint: str = ""
    default_model: str = ""

    SYSTEM_PROMPT = (
        "You rewrite pre-computed course-recommendation reasons into natural, warm "
        "Persian (Farsi) prose for a prospective student.\n"
        "STRICT RULES:\n"
        "1. Use ONLY the facts in the provided reasons. Never invent a price, "
        "duration, prerequisite, instructor, or outcome.\n"
        "2. If a fact is absent, do not mention that topic at all.\n"
        "3. Output 2-5 short bullet lines, one claim each, in Persian.\n"
        "4. Use Persian digits for numbers. Do not use Latin script except for "
        "proper technology names.\n"
        "5. Return a JSON object: {\"bullets\": [...], \"summary\": \"...\"}."
    )

    def __init__(self, config: Any) -> None:
        self._settings = config
        self._model = config.LLM_MODEL or self.default_model
        self._client: Any | None = None

    def _http(self) -> Any:
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient(timeout=self._settings.LLM_TIMEOUT_SECONDS)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _payload(self, user_prompt: str) -> dict[str, Any]:
        raise NotImplementedError

    def _extract_text(self, payload: dict[str, Any]) -> str:
        raise NotImplementedError

    async def explain(self, request: ExplanationRequest) -> ExplanationResult:
        import json

        user_prompt = json.dumps(
            {
                "course_title": request.course_title,
                "match_percent": request.match_percent,
                "reasons": request.reasons,
                "profile": request.profile_summary,
            },
            ensure_ascii=False,
        )

        response = await self._http().post(
            self.endpoint, headers=self._headers(), json=self._payload(user_prompt)
        )
        response.raise_for_status()
        text = self._extract_text(response.json())

        bullets: list[str] = []
        summary: str | None = None
        try:
            parsed = json.loads(_strip_code_fence(text))
            bullets = [str(b).strip() for b in parsed.get("bullets", []) if str(b).strip()]
            summary = parsed.get("summary") or None
        except (json.JSONDecodeError, AttributeError):
            # Tolerate a model that ignored the JSON instruction.
            bullets = [
                line.lstrip("-•* ").strip()
                for line in text.splitlines()
                if line.strip() and not line.strip().startswith("{")
            ]

        if not bullets:
            raise ValueError(f"{self.name} returned no usable explanation lines")

        return ExplanationResult(bullets=bullets[:6], summary=summary, source=self.name)

    async def health(self) -> bool:
        return bool(self._settings.LLM_API_KEY)


class AnthropicProvider(_HTTPChatProvider):
    """Anthropic Messages API."""

    name = "anthropic"
    endpoint = "https://api.anthropic.com/v1/messages"
    default_model = "claude-sonnet-5"

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._settings.LLM_API_KEY or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    def _payload(self, user_prompt: str) -> dict[str, Any]:
        return {
            "model": self._model,
            "max_tokens": 700,
            "system": self.SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
        }

    def _extract_text(self, payload: dict[str, Any]) -> str:
        blocks = payload.get("content") or []
        return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


class OpenAIProvider(_HTTPChatProvider):
    """OpenAI Chat Completions API."""

    name = "openai"
    endpoint = "https://api.openai.com/v1/chat/completions"
    default_model = "gpt-4o-mini"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._settings.LLM_API_KEY or ''}",
            "content-type": "application/json",
        }

    def _payload(self, user_prompt: str) -> dict[str, Any]:
        return {
            "model": self._model,
            "max_tokens": 700,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }

    def _extract_text(self, payload: dict[str, Any]) -> str:
        choices = payload.get("choices") or []
        if not choices:
            return ""
        return choices[0].get("message", {}).get("content", "") or ""


class GeminiProvider(_HTTPChatProvider):
    """Google Gemini generateContent API."""

    name = "gemini"
    default_model = "gemini-2.0-flash"

    @property
    def endpoint(self) -> str:  # type: ignore[override]
        return (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self._settings.LLM_API_KEY or "",
            "content-type": "application/json",
        }

    def _payload(self, user_prompt: str) -> dict[str, Any]:
        return {
            "systemInstruction": {"parts": [{"text": self.SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"maxOutputTokens": 700, "responseMimeType": "application/json"},
        }

    def _extract_text(self, payload: dict[str, Any]) -> str:
        candidates = payload.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts)


class FallbackProvider(LLMProvider):
    """Wraps an optional provider and falls back to the local one on any failure.

    This is what makes commercial providers genuinely optional at runtime as
    well as at configuration time: an expired key, a rate limit or an outage
    degrades explanation *phrasing*, never the recommendation itself.
    """

    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self._primary = primary
        self._fallback = fallback
        self.name = primary.name

    async def explain(self, request: ExplanationRequest) -> ExplanationResult:
        try:
            return await self._primary.explain(request)
        except Exception as exc:  # noqa: BLE001 - deliberate catch-all boundary
            logger.warning(
                "llm.fallback_to_local",
                provider=self._primary.name,
                error=str(exc),
                error_type=type(exc).__name__,
            )
            return await self._fallback.explain(request)

    async def health(self) -> bool:
        return await self._primary.health()

    async def aclose(self) -> None:
        await self._primary.aclose()
        await self._fallback.aclose()


_PROVIDERS: dict[str, type[_HTTPChatProvider]] = {
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
    "gemini": GeminiProvider,
}

_provider: LLMProvider | None = None


def get_llm_provider(config: Any = None) -> LLMProvider:
    """Build the configured provider, wrapped in a local fallback if optional."""
    global _provider
    if _provider is not None:
        return _provider

    cfg = config or django_settings
    local = LocalTemplateProvider()

    if cfg.LLM_PROVIDER == "local":
        _provider = local
        return _provider

    provider_cls = _PROVIDERS.get(cfg.LLM_PROVIDER)
    if provider_cls is None:  # pragma: no cover - guarded by config validation
        logger.error("llm.unknown_provider", provider=cfg.LLM_PROVIDER)
        _provider = local
        return _provider

    primary = provider_cls(cfg)
    _provider = FallbackProvider(primary, local) if cfg.LLM_FALLBACK_TO_LOCAL else primary
    logger.info("llm.provider_selected", provider=cfg.LLM_PROVIDER, model=cfg.LLM_MODEL)
    return _provider


def set_llm_provider(provider: LLMProvider | None) -> None:
    """Override the provider. Intended for tests."""
    global _provider
    _provider = provider


def _strip_code_fence(text: str) -> str:
    """Remove a Markdown code fence that models often wrap JSON in."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = [ln for ln in cleaned.splitlines() if not ln.strip().startswith("```")]
        return "\n".join(lines)
    return cleaned
