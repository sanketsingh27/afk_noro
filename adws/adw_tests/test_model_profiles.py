#!/usr/bin/env -S uv run
# /// script
# dependencies = ["pyyaml", "pydantic"]
# ///

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adw_modules.model_profiles import load_model_profiles, resolve_model_for_command


def write_profiles(text: str) -> str:
    tmp = tempfile.NamedTemporaryFile("w", suffix=".yml", delete=False)
    tmp.write(text)
    tmp.close()
    return tmp.name




def test_resolve_heavy_command_to_codex_model():
    path = write_profiles(
        """
default_profile: base
profiles:
  fast:
    model: openai-codex/gpt-5.5
  base:
    model: openai-codex/gpt-5.5
  heavy:
    model: openai-codex/gpt-5.5
commands:
  implement: heavy
  classify_adw: fast
""".strip()
    )

    profiles = load_model_profiles(path)

    assert resolve_model_for_command("/implement", "heavy", profiles) == "openai-codex/gpt-5.5"
    assert resolve_model_for_command("implement", "heavy", profiles) == "openai-codex/gpt-5.5"


def test_base_model_set_uses_base_profile_when_command_unspecified():
    path = write_profiles(
        """
default_profile: base
profiles:
  base:
    model: openai-codex/gpt-5.5
  heavy:
    model: openai-codex/gpt-5.5
commands: {}
""".strip()
    )

    profiles = load_model_profiles(path)

    assert resolve_model_for_command("/unknown", "base", profiles) == "openai-codex/gpt-5.5"


def test_explicit_adw_model_override_wins():
    path = write_profiles(
        """
default_profile: base
profiles:
  base:
    model: openai-codex/gpt-5.5
commands:
  implement: base
""".strip()
    )

    previous = os.environ.get("ADW_OMP_MODEL")
    os.environ["ADW_OMP_MODEL"] = "openai-codex/custom-codex"
    try:
        profiles = load_model_profiles(path)
        assert resolve_model_for_command("/implement", "base", profiles) == "openai-codex/custom-codex"
    finally:
        if previous is None:
            os.environ.pop("ADW_OMP_MODEL", None)
        else:
            os.environ["ADW_OMP_MODEL"] = previous


def main() -> int:
    test_resolve_heavy_command_to_codex_model()
    test_base_model_set_uses_base_profile_when_command_unspecified()
    test_explicit_adw_model_override_wins()
    print("✅ model profile tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
