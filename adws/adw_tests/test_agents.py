#!/usr/bin/env -S uv run
# /// script
# dependencies = ["python-dotenv", "pydantic"]
# ///

"""
Test OMP Agent Models - Verify the configured OMP/Codex profile works.

This script tests that the OMP-backed agent runtime can execute a simple prompt.
Real execution is opt-in via ADW_RUN_REAL_OMP_TESTS=1.
"""

import sys
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adw_modules.data_types import AgentPromptRequest, AgentPromptResponse
from adw_modules.agent import run_omp_rpc, prompt_agent_with_retry
from adw_modules.utils import make_adw_id

# Load environment variables
load_dotenv()

# Test configuration
MODELS = ["openai-codex/gpt-5.5"]
TEST_PROMPT = """You are a helpful assistant. Please respond to this OMP runtime test with:
1. Confirm you received this message
2. State which OMP model selector you are running under, if visible
3. Say "Test successful!"

Keep your response brief."""


def safe_model_label(model: str) -> str:
    """Return a filesystem-safe label for an OMP model selector."""
    return model.replace("/", "_")


def test_model(model: str, adw_id: str) -> tuple[bool, str]:
    """Test a specific model and return success status and message."""
    print(f"\n{'='*50}")
    print(f"Testing model: {model}")
    print(f"{'='*50}")

    # Create output file path
    model_label = safe_model_label(model)
    output_file = f"logs/{adw_id}/agent_test_{model_label}.jsonl"

    # Create request
    request = AgentPromptRequest(
        prompt=TEST_PROMPT,
        adw_id=adw_id,
        agent_name=f"test_{model_label}",
        model=model,
        permission_mode="write",
        output_file=output_file
    )

    try:
        # Execute prompt
        print(f"Executing prompt for {model}...")
        response: AgentPromptResponse = run_omp_rpc(request)

        if response.success:
            print(f"✅ {model} - Success!")
            print(f"Session ID: {response.session_id}")
            print(f"Response preview: {response.output[:200]}...")
            return True, f"{model}: Success"
        else:
            print(f"❌ {model} - Failed!")
            print(f"Error: {response.output}")
            return False, f"{model}: {response.output}"

    except Exception as e:
        error_msg = f"Exception: {str(e)}"
        print(f"❌ {model} - Exception!")
        print(error_msg)
        return False, f"{model}: {error_msg}"


def test_retry_functionality(adw_id: str) -> tuple[bool, str]:
    """Test the OMP retry functionality with a simple prompt."""
    print(f"\n{'='*50}")
    print(f"Testing retry functionality")
    print(f"{'='*50}")

    # Create a simple test prompt
    test_prompt = "Say 'Hello from retry test' and nothing else."

    # Create output file path
    output_file = f"logs/{adw_id}/retry_test.jsonl"

    # Create request
    request = AgentPromptRequest(
        prompt=test_prompt,
        adw_id=adw_id,
        agent_name="retry_test",
        model=MODELS[0],
        permission_mode="write",
        output_file=output_file
    )

    try:
        # Test with retry wrapper (should work even on first try)
        print("Testing prompt_agent_with_retry...")
        response = prompt_agent_with_retry(
            request, max_retries=2, retry_delays=[1, 2]
        )

        if response.success:
            print(f"✅ Retry test - Success!")
            print(f"Response: {response.output}")
            print(f"Retry code: {response.retry_code}")
            return True, "Retry functionality test: Success"
        else:
            print(f"❌ Retry test - Failed!")
            print(f"Error: {response.output}")
            print(f"Retry code: {response.retry_code}")
            return False, f"Retry functionality test: {response.output}"

    except Exception as e:
        error_msg = f"Exception: {str(e)}"
        print(f"❌ Retry test - Exception!")
        print(error_msg)
        return False, f"Retry functionality test: {error_msg}"


def main() -> int:
    """Run real OMP tests for all configured models in parallel."""
    if os.getenv("ADW_RUN_REAL_OMP_TESTS") != "1":
        print("Skipping real OMP agent test. Set ADW_RUN_REAL_OMP_TESTS=1 to enable.")
        return 0

    # Generate ADW ID for this test run
    adw_id = make_adw_id()

    print("Testing OMP agent runtime with configured models (in parallel)")
    print(f"ADW ID: {adw_id}")
    print(f"Models to test: {', '.join(MODELS)}")
    print("Starting parallel execution...")

    # Track results
    results = {}
    all_success = True

    # Run tests in parallel
    with ThreadPoolExecutor(max_workers=len(MODELS)) as executor:
        # Submit all test tasks
        future_to_model = {
            executor.submit(test_model, model, adw_id): model for model in MODELS
        }

        # Process results as they complete
        for future in as_completed(future_to_model):
            model = future_to_model[future]
            try:
                success, message = future.result()
                results[model] = (success, message)
                if not success:
                    all_success = False
            except Exception as e:
                results[model] = (False, f"Exception during test: {str(e)}")
                all_success = False
                print(f"❌ {model} - Exception during parallel execution: {str(e)}")

    # Run retry functionality test
    retry_success, retry_message = test_retry_functionality(adw_id)
    results["retry_test"] = (retry_success, retry_message)
    if not retry_success:
        all_success = False

    # Summary (ordered by original MODELS list + retry test)
    print(f"\n{'='*50}")
    print("Test Summary")
    print(f"{'='*50}")

    for model in MODELS:
        if model in results:
            success, message = results[model]
            status = "✅ PASS" if success else "❌ FAIL"
            print(f"{status} - {message}")

    # Print retry test result
    if "retry_test" in results:
        success, message = results["retry_test"]
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"{status} - {message}")

    print(
        f"\nOverall: {'✅ All tests passed!' if all_success else '❌ Some tests failed!'}"
    )

    # Exit with appropriate code
    return 0 if all_success else 1


if __name__ == "__main__":
    sys.exit(main())
