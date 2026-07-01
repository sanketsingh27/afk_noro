"""OMP-backed agent runtime helpers for ADW workflows."""

import os
import re
import time

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv() -> None:
        return None

from .data_types import (
    AgentPromptRequest,
    AgentPromptResponse,
    AgentTemplateRequest,
    RetryCode,
)
from .omp_runner import run_omp_rpc

# Load environment variables
load_dotenv()


def save_prompt(prompt: str, adw_id: str, agent_name: str = "ops") -> None:
    """Save a prompt to the appropriate logging directory."""
    # Extract slash command from prompt
    match = re.match(r"^(/\w+)", prompt)
    if not match:
        return

    slash_command = match.group(1)
    # Remove leading slash for filename
    command_name = slash_command[1:]

    # Create directory structure at project root (parent of adws)
    # __file__ is in adws/adw_modules/, so we need to go up 3 levels to get to project root
    project_root = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )
    prompt_dir = os.path.join(project_root, "agents", adw_id, agent_name, "prompts")
    os.makedirs(prompt_dir, exist_ok=True)

    # Save prompt to file
    prompt_file = os.path.join(prompt_dir, f"{command_name}.txt")
    with open(prompt_file, "w") as f:
        f.write(prompt)


def project_root() -> str:
    """Return the repository root directory."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def build_prompt_from_template_request(request: AgentTemplateRequest) -> str:
    """Build the OMP prompt text from an ADW template request."""
    return f"{request.slash_command} {' '.join(request.args)}".strip()


def prompt_agent_with_retry(
    request: AgentPromptRequest,
    max_retries: int = 3,
    retry_delays: list[int] | None = None,
) -> AgentPromptResponse:
    """Execute the configured agent runtime with retry logic for transient failures."""
    if retry_delays is None:
        retry_delays = [1, 3, 5]

    last_response: AgentPromptResponse | None = None

    for attempt in range(max_retries + 1):
        if attempt > 0:
            delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
            time.sleep(delay)

        response = run_omp_rpc(request)
        last_response = response

        if response.success or response.retry_code == RetryCode.NONE:
            return response

        if response.retry_code not in {
            RetryCode.TIMEOUT_ERROR,
            RetryCode.EXECUTION_ERROR,
            RetryCode.ERROR_DURING_EXECUTION,
        }:
            return response

    return last_response


def execute_template(request: AgentTemplateRequest) -> AgentPromptResponse:
    """Execute an ADW template request through the OMP agent runtime."""
    prompt = build_prompt_from_template_request(request)
    save_prompt(prompt, request.adw_id, request.agent_name)

    from .state import ADWState
    from .model_profiles import load_model_profiles, resolve_model_for_command

    state = ADWState.load(request.adw_id)
    model_set = "base"
    if state:
        model_set = state.get("model_set", "base")

    model = request.model or resolve_model_for_command(
        request.slash_command,
        model_set,
        load_model_profiles(),
    )

    output_dir = os.path.join(project_root(), "agents", request.adw_id, request.agent_name)
    os.makedirs(output_dir, exist_ok=True)

    prompt_request = AgentPromptRequest(
        prompt=prompt,
        adw_id=request.adw_id,
        agent_name=request.agent_name,
        model=model,
        permission_mode=os.getenv("ADW_OMP_PERMISSION_MODE", "write"),
        output_file=os.path.join(output_dir, "raw_output.jsonl"),
        working_dir=request.working_dir,
    )

    return prompt_agent_with_retry(prompt_request)
