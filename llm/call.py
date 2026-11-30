import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from .base import LLMProvider
from .cli_provider import DEFAULT_TIMEOUT_SECONDS, CliProvider
from .mock import MockProvider
from .openrouter import DEFAULT_API_KEY_VARIABLE, OpenRouterProvider

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


def setting(config: Mapping[str, Any], name: str, default: Any = None) -> Any:
    """A config.json entry in kebab-case (system-prompt) or snake_case (system_prompt)."""
    snake_case_name = name.replace("-", "_")
    if name in config:
        return config[name]
    return config.get(snake_case_name, default)


def load_config(config_path: str | Path = CONFIG_PATH) -> dict[str, Any]:
    """config.json, or only the mock provider when it does not exist."""
    path = Path(config_path)
    if not path.is_file():
        return {"provider": "mock"}
    config_text = path.read_text(encoding="utf-8")
    return json.loads(config_text)


def load_environment(
    config_path: str | Path = CONFIG_PATH, env_file: str | Path | None = None
) -> dict[str, str]:
    """
    The variables the AI settings come from: .env next to config.json, then env_file
    (e.g. .env.codex), then the shell; a later source wins. A given env_file must exist.
    Nothing is written to os.environ, and it runs per prompt, so .env edits count at once.
    """
    personal_env_file = Path(config_path).resolve().parent / ".env"
    file_paths = [personal_env_file]
    if env_file:
        env_file_path = Path(env_file)
        if not env_file_path.is_file():
            raise FileNotFoundError(f"The env file '{env_file}' does not exist.")
        file_paths.append(env_file_path)

    environment: dict[str, str] = {}
    for file_path in file_paths:
        for name, value in dotenv_values(file_path).items():
            if value is not None:
                environment[name] = value
    environment.update(os.environ)
    return environment


def provider_variable_name(provider_name: str, setting_name: str) -> str:
    """
    The environment variable for one provider's setting, e.g. NOMO_CLAUDE_CODE_MODEL.
    It names the provider, so a model meant for one AI never reaches another one
    when a .env.<provider> preset switches the provider.
    """
    upper_provider_name = provider_name.upper()
    variable_provider_name = re.sub(r"[^A-Z0-9]", "_", upper_provider_name)
    upper_setting_name = setting_name.upper()
    return f"NOMO_{variable_provider_name}_{upper_setting_name}"


def first_set_value(environment: Mapping[str, str], names: list[str]) -> str:
    """The first variable that is set and not empty, or ''."""
    for name in names:
        value = environment.get(name)
        if value:
            return value
    return ""


def get_provider(
    config: Mapping[str, Any], environment: Mapping[str, str] | None = None
) -> LLMProvider:
    """
    The AI provider config.json selects. NOMO_PROVIDER, NOMO_<PROVIDER>_MODEL and
    NOMO_<PROVIDER>_EFFORT from the environment win over config.json.
    """
    if environment is None:
        environment = os.environ
    configured_name = config.get("provider", "mock")
    provider_name = first_set_value(environment, ["NOMO_PROVIDER"]) or configured_name
    provider_name = provider_name.lower()
    providers_config = config.get("providers", {})
    provider_config = providers_config.get(provider_name, {})

    model_variables = [provider_variable_name(provider_name, "model")]
    if provider_name == "openrouter":
        # OPENROUTER_MODEL is the older name of NOMO_OPENROUTER_MODEL
        model_variables.append("OPENROUTER_MODEL")
    effort_variables = [provider_variable_name(provider_name, "effort")]
    model = first_set_value(environment, model_variables) or provider_config.get(
        "model", ""
    )
    effort = first_set_value(environment, effort_variables) or provider_config.get(
        "effort", ""
    )

    if provider_config.get("type") == "cli":
        return CliProvider(
            command=provider_config.get("command", []),
            model=model,
            effort=effort,
            effort_arguments=setting(provider_config, "effort-arguments", []),
            timeout=provider_config.get("timeout", DEFAULT_TIMEOUT_SECONDS),
        )
    if provider_name == "openrouter":
        # api_key names the environment variable that holds the key
        key_variable = setting(provider_config, "api-key") or DEFAULT_API_KEY_VARIABLE
        api_key = first_set_value(environment, [key_variable, DEFAULT_API_KEY_VARIABLE])
        return OpenRouterProvider(
            model=model or "recursive/flint-v1.0:free",
            effort=effort,
            api_key=api_key,
            base_url=setting(provider_config, "base-url", ""),
        )
    if provider_name == "mock":
        return MockProvider()

    raise ValueError(
        f"Unknown AI provider '{provider_name}'. Use mock, openrouter, or an entry "
        'under providers in config.json that has "type": "cli".'
    )


def call_llm(
    system_prompt: str,
    user_prompt: str,
    config_path: str | Path = CONFIG_PATH,
    env_file: str | Path | None = None,
) -> str:
    """Asks the AI that config.json and the environment select, reading both anew."""
    config = load_config(config_path)
    environment = load_environment(config_path, env_file)
    provider = get_provider(config, environment)
    return provider.call(system_prompt=system_prompt, user_prompt=user_prompt)
