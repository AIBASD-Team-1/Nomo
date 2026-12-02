import json
import urllib.error
import urllib.request

from .base import LLMProvider

DEFAULT_API_KEY_VARIABLE = "OPENROUTER_API_KEY"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
REQUEST_TIMEOUT_SECONDS = 40


class OpenRouterProvider(LLMProvider):
    """OpenRouter chat completions (free models only)."""

    def __init__(
        self,
        model: str = "recursive/flint-v1.0:free",
        effort: str = "",
        api_key: str = "",
        base_url: str = "",
    ):
        self.model = model
        self.effort = effort
        self.api_key = api_key
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")

    def call(self, system_prompt: str, user_prompt: str) -> str:
        if not self.api_key:
            raise ValueError(
                "The OpenRouter API key is not set. Add OPENROUTER_API_KEY=... to your "
                ".env file (or the variable that api_key in config.json names)."
            )

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/TUGraz/Nomo",
            "X-Title": "Nomo CAD CLI",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if self.effort:
            # OpenRouter's reasoning setting; models without reasoning ignore it
            payload["reasoning"] = {"effort": self.effort}
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request, timeout=REQUEST_TIMEOUT_SECONDS
            ) as response:
                response_text = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            error_text = error.read().decode("utf-8", errors="ignore")
            raise RuntimeError(
                f"OpenRouter API error (HTTP {error.code}): {error_text}"
            ) from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"OpenRouter network error: {error.reason}") from error

        result = json.loads(response_text)
        choices = result.get("choices")
        if not choices:
            raise RuntimeError(f"OpenRouter returned no answer: {response_text[:500]}")
        return choices[0]["message"].get("content") or ""
