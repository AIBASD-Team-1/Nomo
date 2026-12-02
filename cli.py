import argparse
import sys
from pathlib import Path

from catalog import build_system_prompt, load_catalog
from llm.call import (
    CONFIG_PATH,
    get_provider,
    load_config,
    load_environment,
    setting,
)

DEFAULT_OUTPUT_FILE = "output/response.text"
DEFAULT_SYSTEM_PROMPT = "You are Nomo CAD assistant."


def save_response(text: str, output_path: str) -> None:
    """Save response text to the designated output file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"\n[Saved response to: {path}]")


def main():
    # Arabic replies must print on Windows consoles that default to cp1252
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Nomo CLI - Design Description to LLM")
    parser.add_argument(
        "prompt", nargs="?", help="User prompt / description (optional)"
    )
    parser.add_argument(
        "--config",
        default=str(CONFIG_PATH),
        help="Path to config.json (default: the one next to cli.py)",
    )
    parser.add_argument(
        "--env-file",
        help="Extra .env file, e.g. .env.codex (wins over .env)",
    )
    args = parser.parse_args()
    try:
        environment = load_environment(args.config, args.env_file)
    except FileNotFoundError as error:
        parser.error(str(error))

    config = load_config(args.config)
    base_prompt = setting(config, "system-prompt", DEFAULT_SYSTEM_PROMPT)
    output_file = setting(config, "output-file", DEFAULT_OUTPUT_FILE)

    prompt = args.prompt
    if not prompt:
        print("=== Nomo CAD CLI ===")
        active_provider = environment.get("NOMO_PROVIDER") or config.get("provider")
        print(f"Active Provider: {active_provider}")
        try:
            prompt = input("\nEnter your user prompt: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nAborted.")
            sys.exit(0)

    if not prompt:
        print("Error: No prompt provided. Exiting.")
        sys.exit(1)

    print("\nCalling LLM...")
    try:
        provider = get_provider(config, environment)
        system_prompt = build_system_prompt(base_prompt, load_catalog())
        response_text = provider.call(system_prompt, prompt)
    except (RuntimeError, ValueError, OSError) as error:
        # A missing or failing AI (not installed, not signed in, timeout, unknown
        # provider, missing key): its message is enough, a traceback only hides it
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)

    print("\n--- LLM Response ---")
    print(response_text)
    print("--------------------")

    if output_file:
        save_response(response_text, output_file)


if __name__ == "__main__":
    main()
