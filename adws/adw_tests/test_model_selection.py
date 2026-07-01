#!/usr/bin/env python3
"""Test model selection functionality for ADW workflows."""

import sys
import os
from typing import List, Tuple

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adw_modules.model_profiles import load_model_profiles, resolve_model_for_command


EXPECTED_OMP_SELECTOR = "openai-codex/gpt-5.5"


def test_model_mapping_structure():
    """Test that the OMP model profile structure is correct."""
    print("Testing OMP model profile structure...")

    profiles = load_model_profiles()
    missing_profiles = [
        profile_name
        for profile_name in ("base", "heavy")
        if profile_name not in profiles.profiles
    ]

    if missing_profiles:
        print(f"❌ Missing model profiles: {missing_profiles}")
    else:
        print("✅ Base and heavy model profiles are configured")

    missing_models = [
        profile_name
        for profile_name, profile in profiles.profiles.items()
        if not profile.model
    ]

    if missing_models:
        print(f"❌ Profiles missing OMP selectors: {missing_models}")
    else:
        print("✅ All profiles define OMP selectors")

    return len(missing_profiles) == 0 and len(missing_models) == 0


def test_model_mapping_lookups():
    """Test OMP model profile lookups through resolve_model_for_command."""
    print("\nTesting OMP model profile lookups...")

    profiles = load_model_profiles()
    test_cases: List[Tuple[str, str, str]] = [
        ("/implement", "base", EXPECTED_OMP_SELECTOR),
        ("/implement", "heavy", EXPECTED_OMP_SELECTOR),
        ("/classify_issue", "base", EXPECTED_OMP_SELECTOR),
    ]

    all_passed = True
    for command, model_set, expected in test_cases:
        result = resolve_model_for_command(command, model_set, profiles)
        if result == expected:
            print(f"✅ {command} with {model_set} → {result}")
        else:
            print(f"❌ {command} with {model_set} → {result} (expected {expected})")
            all_passed = False

    return all_passed


def test_model_differences():
    """Show which configured profiles resolve to different OMP selectors."""
    print("\nOMP model profile selectors:")

    profiles = load_model_profiles()
    for profile_name, profile in profiles.profiles.items():
        print(f"  {profile_name}: {profile.model}")

    base_model = profiles.profiles.get("base")
    heavy_model = profiles.profiles.get("heavy")
    if base_model and heavy_model and base_model.model == heavy_model.model:
        print("\nBase and heavy profiles use the same OMP selector")
    elif base_model and heavy_model:
        print(
            "\nBase and heavy profiles differ: "
            f"base={base_model.model}, heavy={heavy_model.model}"
        )


def test_resolve_model_for_command():
    """Test resolve_model_for_command with OMP selectors."""
    print("\nTesting resolve_model_for_command...")

    profiles = load_model_profiles()
    all_passed = True

    for command, model_set in (
        ("/implement", "base"),
        ("/implement", "heavy"),
        ("/classify_issue", "base"),
    ):
        model = resolve_model_for_command(command, model_set, profiles)
        if model == EXPECTED_OMP_SELECTOR:
            print(f"✅ {command} with model_set='{model_set}' → {model}")
        else:
            print(
                f"❌ {command} with model_set='{model_set}' → {model} "
                f"(expected {EXPECTED_OMP_SELECTOR})"
            )
            all_passed = False

    return all_passed


def main():
    """Run all tests."""
    print("ADW OMP Model Selection Tests")
    print("=" * 50)

    all_tests_passed = True

    # Run tests
    if not test_model_mapping_structure():
        all_tests_passed = False

    if not test_model_mapping_lookups():
        all_tests_passed = False

    test_model_differences()

    if not test_resolve_model_for_command():
        all_tests_passed = False

    print("\n" + "=" * 50)
    if all_tests_passed:
        print("✅ All tests passed!")
        return 0
    else:
        print("❌ Some tests failed!")
        return 1


if __name__ == "__main__":
    sys.exit(main())