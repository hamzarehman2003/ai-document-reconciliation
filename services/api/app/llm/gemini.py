"""Read documents with Google Gemini, using the official google-genai SDK."""

import time

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.llm.base import ExtractionResult, PermanentExtractionError, PreparedDocument
from app.llm.email import EmailDraft, VendorEmailFacts, build_email_prompt
from app.llm.prompt import build_prompt
from app.llm.schema import DocumentExtraction

REQUEST_TIMEOUT_MS = 120_000
# Busy, rate-limited or a server hiccup: worth trying again later.
RETRYABLE_CODES = {408, 429, 500, 502, 503, 504}


def make_client(api_key: str) -> genai.Client | None:
    if not api_key:
        return None
    return genai.Client(
        api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
    )


def generate(
    client: genai.Client,
    model: str,
    contents: list[types.Part],
    config: types.GenerateContentConfig,
) -> types.GenerateContentResponse:
    """One request. Temporary problems raise RuntimeError (worth retrying later),
    a rejected request raises PermanentExtractionError."""
    try:
        return client.models.generate_content(
            model=model, contents=contents, config=config
        )
    except errors.APIError as error:
        if error.code in RETRYABLE_CODES:
            # A normal exception: the worker retries with backoff.
            raise RuntimeError(
                f"Gemini is temporarily unavailable ({error.code} {error.status})."
            ) from error
        raise PermanentExtractionError(
            f"Gemini rejected the request ({error.code} {error.status})."
        ) from error
    except Exception as error:
        # Timeouts, no internet, DNS failures...: temporary, so retried.
        raise RuntimeError(
            "Could not reach Gemini (network problem or timeout)."
        ) from error


class GeminiExtractor:
    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self._client = make_client(api_key)

    def extract(self, document: PreparedDocument) -> ExtractionResult:
        """Send the page images (and any PDF text) and get validated data back."""
        if self._client is None:
            raise PermanentExtractionError("GEMINI_API_KEY is not set in .env.")

        parts = [
            types.Part.from_bytes(data=image.data, mime_type=image.mime_type)
            for image in document.images
        ]
        parts.append(types.Part.from_text(text=build_prompt(document.text)))
        config = types.GenerateContentConfig(
            temperature=0,
            response_mime_type="application/json",
            response_json_schema=DocumentExtraction.model_json_schema(),
        )

        started = time.monotonic()
        response = generate(self._client, self.model, parts, config)
        duration_ms = int((time.monotonic() - started) * 1000)

        try:
            data = DocumentExtraction.model_validate_json(response.text or "")
        except ValidationError as error:
            # Rare; usually fine on the next try, so let the worker retry.
            raise ValueError("Gemini's answer did not match the schema.") from error

        usage = response.usage_metadata
        return ExtractionResult(
            data=data,
            model=response.model_version or self.model,
            input_tokens=usage.prompt_token_count if usage else None,
            output_tokens=usage.candidates_token_count if usage else None,
            duration_ms=duration_ms,
        )


class GeminiEmailWriter:
    """Words an email from facts the app gives it (see app/llm/email.py)."""

    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self._client = make_client(api_key)

    def draft_vendor_email(self, facts: VendorEmailFacts) -> EmailDraft:
        if self._client is None:
            raise PermanentExtractionError("GEMINI_API_KEY is not set in .env.")
        config = types.GenerateContentConfig(
            temperature=0.2,
            response_mime_type="application/json",
            response_json_schema=EmailDraft.model_json_schema(),
        )
        prompt = [types.Part.from_text(text=build_email_prompt(facts))]
        response = generate(self._client, self.model, prompt, config)
        try:
            return EmailDraft.model_validate_json(response.text or "")
        except ValidationError as error:
            raise ValueError("Gemini's answer did not match the schema.") from error
