# Port ADW to OMP + Codex CLI Auth Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port ADW from direct Claude Code execution to OMP as the execution runtime, using OpenAI Codex auth/model routing rather than Anthropic or OpenAI API-key-only operation.

**Architecture:** Keep ADW's existing Python workflow orchestration, GitHub integration, worktree isolation, and state machine. Replace only the agent execution boundary behind `execute_template()` with an OMP RPC runner, then move prompt source of truth from `.claude/commands` to `.omp/commands`. ADW maps `model_set base/heavy` to OMP model selectors, with Codex-auth models preferred.

**Tech Stack:** Python `uv` single-file ADW scripts, Pydantic models, OMP RPC JSONL over stdio, OMP `.omp/commands`, OMP `.omp/config.yml`, OMP `.omp/hooks`, Codex/OpenAI model selectors via OMP.

---

## Grounded current-state facts

- `adws/adw_modules/agent.py` is the direct Claude Code integration. It defines `CLAUDE_PATH`, runs `claude -p`, passes `--model`, `--output-format stream-json`, `--verbose`, and `--dangerously-skip-permissions`, then parses Claude JSONL output.
- `adws/adw_modules/data_types.py` constrains models to `Literal["sonnet", "opus"]` in `AgentPromptRequest` and `AgentTemplateRequest`.
- `adws/adw_modules/utils.py` requires `ANTHROPIC_API_KEY` and `CLAUDE_CODE_PATH`.
- `adws/adw_modules/workflow_ops.py` and workflow scripts already use `AgentTemplateRequest` plus `execute_template()`, which is the seam to preserve.
- `.claude/commands/*.md` currently stores prompt templates. OMP can discover `.claude/commands`, but `.omp/commands` has higher native priority and should become the final source of truth.
- `.env.sample` currently documents Anthropic/Claude as required.
- `adws/adw_tests/test_model_selection.py`, `adws/adw_tests/test_agents.py`, and `adws/adw_tests/health_check.py` are Claude/model-name-specific.

## Important product decision

This plan interprets "Codex CLI, not API" as:

1. Do not require `OPENAI_API_KEY` for ADW.
2. Prefer OMP's `openai-codex` provider/auth path or OMP login flow, so the user can authenticate through Codex-style OAuth/token handling.
3. Do not build a direct `codex` binary subprocess adapter in ADW unless OMP cannot access the required Codex-auth models.

Reason: the chosen runtime is OMP. ADW should call OMP, not shell out to Codex CLI and OMP at the same time. If a hard requirement later says "ADW must literally execute the `codex` binary", that becomes a different adapter and should be handled as a fallback, not the primary path.

## File structure after migration

```text
.omp/
  config.yml                  # project OMP model/tool config
  commands/                   # canonical ADW prompt commands
    bug.md
    chore.md
    classify_adw.md
    classify_issue.md
    commit.md
    document.md
    feature.md
    generate_branch_name.md
    implement.md
    install_worktree.md
    patch.md
    pull_request.md
    resolve_failed_e2e_test.md
    resolve_failed_test.md
    review.md
    test.md
    test_e2e.md
    track_agentic_kpis.md
    e2e/
      test_basic_query.md
      test_complex_query.md
      test_disable_input_debounce.md
      test_export_functionality.md
      test_random_query_generator.md
      test_sql_injection.md
  hooks/
    pre/
      safety.ts               # OMP tool-call safety policy

adws/
  adw_model_profiles.yml      # ADW command -> OMP model/profile mapping
  adw_modules/
    agent.py                  # public compatibility API; delegates to OMP runner
    omp_runner.py             # OMP RPC subprocess lifecycle + event parser
    model_profiles.py         # loads ADW model profile mapping
    data_types.py             # provider-neutral request/response types
    utils.py                  # OMP-aware env filtering/validation
  adw_tests/
    test_omp_runner.py
    test_model_profiles.py
    test_agent_runtime.py
    test_health_check_omp.py
```

---

## Task 1: Add ADW model profile config for Codex-backed OMP

**Files:**
- Create: `adws/adw_model_profiles.yml`
- Create: `adws/adw_modules/model_profiles.py`
- Test: `adws/adw_tests/test_model_profiles.py`

- [ ] **Step 1: Create failing tests for profile loading**

Create `adws/adw_tests/test_model_profiles.py`:

```python
#!/usr/bin/env -S uv run
# /// script
# dependencies = ["pyyaml", "pydantic"]
# ///

import os
import sys
import tempfile
from pathlib import Path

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
    model: openai-codex/gpt-5.3-codex
  base:
    model: openai-codex/gpt-5.3-codex
  heavy:
    model: openai-codex/gpt-5.3-codex
commands:
  implement: heavy
  classify_adw: fast
""".strip()
    )

    profiles = load_model_profiles(path)

    assert resolve_model_for_command("/implement", "heavy", profiles) == "openai-codex/gpt-5.3-codex"
    assert resolve_model_for_command("implement", "heavy", profiles) == "openai-codex/gpt-5.3-codex"


def test_base_model_set_uses_base_profile_when_command_unspecified():
    path = write_profiles(
        """
default_profile: base
profiles:
  base:
    model: openai-codex/gpt-5.3-codex
  heavy:
    model: openai-codex/gpt-5.3-codex
commands: {}
""".strip()
    )

    profiles = load_model_profiles(path)

    assert resolve_model_for_command("/unknown", "base", profiles) == "openai-codex/gpt-5.3-codex"


def test_explicit_adw_model_override_wins(monkeypatch):
    path = write_profiles(
        """
default_profile: base
profiles:
  base:
    model: openai-codex/gpt-5.3-codex
commands:
  implement: base
""".strip()
    )
    monkeypatch.setenv("ADW_OMP_MODEL", "openai-codex/custom-codex")

    profiles = load_model_profiles(path)

    assert resolve_model_for_command("/implement", "base", profiles) == "openai-codex/custom-codex"
```

- [ ] **Step 2: Run failing test**

Run:

```bash
uv run adws/adw_tests/test_model_profiles.py
```

Expected before implementation:

```text
ModuleNotFoundError: No module named 'adw_modules.model_profiles'
```

- [ ] **Step 3: Implement model profile loader**

Create `adws/adw_modules/model_profiles.py`:

```python
"""ADW model profile mapping for OMP-backed execution."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

import yaml
from pydantic import BaseModel, Field


class ModelProfile(BaseModel):
    model: str


class ModelProfiles(BaseModel):
    default_profile: str = "base"
    profiles: Dict[str, ModelProfile] = Field(default_factory=dict)
    commands: Dict[str, str] = Field(default_factory=dict)


def default_model_profiles_path() -> str:
    project_root = Path(__file__).resolve().parents[2]
    return str(project_root / "adws" / "adw_model_profiles.yml")


def normalize_command(command: str) -> str:
    return command.removeprefix("/")


def load_model_profiles(path: Optional[str] = None) -> ModelProfiles:
    config_path = path or os.getenv("ADW_MODEL_PROFILES_PATH") or default_model_profiles_path()
    with open(config_path, "r") as f:
        data = yaml.safe_load(f) or {}
    return ModelProfiles.model_validate(data)


def resolve_model_for_command(
    command: str,
    model_set: str = "base",
    profiles: Optional[ModelProfiles] = None,
) -> str:
    explicit = os.getenv("ADW_OMP_MODEL")
    if explicit:
        return explicit

    config = profiles or load_model_profiles()
    normalized = normalize_command(command)
    profile_name = config.commands.get(normalized)

    if model_set == "heavy" and "heavy" in config.profiles:
        profile_name = "heavy" if profile_name in {None, "base"} else profile_name

    if not profile_name:
        profile_name = model_set if model_set in config.profiles else config.default_profile

    profile = config.profiles.get(profile_name)
    if not profile:
        fallback = config.profiles.get(config.default_profile)
        if not fallback:
            raise ValueError(
                f"No model profile found for command={command!r}, model_set={model_set!r}, "
                f"default_profile={config.default_profile!r}"
            )
        return fallback.model

    return profile.model
```

- [ ] **Step 4: Create default Codex-backed profile config**

Create `adws/adw_model_profiles.yml`:

```yaml
default_profile: base

# Model values are OMP selectors. Verify exact model ids with `omp models`.
# This project intentionally prefers Codex-auth models and should not require OPENAI_API_KEY.
profiles:
  fast:
    model: openai-codex/gpt-5.3-codex
  base:
    model: openai-codex/gpt-5.3-codex
  heavy:
    model: openai-codex/gpt-5.3-codex

commands:
  classify_adw: fast
  classify_issue: fast
  generate_branch_name: fast
  commit: fast
  pull_request: base
  install_worktree: base
  track_agentic_kpis: fast

  chore: heavy
  bug: heavy
  feature: heavy
  patch: heavy
  implement: heavy
  resolve_failed_test: heavy
  resolve_failed_e2e_test: heavy
  document: heavy

  test: base
  test_e2e: base
  review: base
```

- [ ] **Step 5: Run test**

Run:

```bash
uv run adws/adw_tests/test_model_profiles.py
```

Expected:

```text
all assertions pass and process exits 0
```

---

## Task 2: Add OMP RPC runner with fake-process test coverage

**Files:**
- Create: `adws/adw_modules/omp_runner.py`
- Create: `adws/adw_tests/test_omp_runner.py`
- Modify: `adws/adw_modules/data_types.py`

- [ ] **Step 1: Add provider-neutral fields to data types**

Modify `adws/adw_modules/data_types.py`:

Change `AgentPromptRequest` from Claude-specific model literals to string model selectors and generic permission mode.

Expected class shape:

```python
class AgentPromptRequest(BaseModel):
    """Agent prompt configuration for OMP-backed ADW execution."""

    prompt: str
    adw_id: str
    agent_name: str = "ops"
    model: Optional[str] = None
    permission_mode: Literal["default", "write", "yolo"] = "write"
    output_file: str
    working_dir: Optional[str] = None
```

Change `AgentTemplateRequest` to:

```python
class AgentTemplateRequest(BaseModel):
    """Agent template execution request."""

    agent_name: str
    slash_command: SlashCommand
    args: List[str]
    adw_id: str
    model: Optional[str] = None
    working_dir: Optional[str] = None
```

Keep `AgentPromptResponse` fields unchanged:

```python
class AgentPromptResponse(BaseModel):
    output: str
    success: bool
    session_id: Optional[str] = None
    retry_code: RetryCode = RetryCode.NONE
```

- [ ] **Step 2: Write runner parser tests**

Create `adws/adw_tests/test_omp_runner.py`:

```python
#!/usr/bin/env -S uv run
# /// script
# dependencies = ["pydantic"]
# ///

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adw_modules.omp_runner import OmpRpcEventCollector


def test_collects_final_text_from_message_updates_and_agent_end():
    collector = OmpRpcEventCollector()

    collector.handle({"type": "ready"})
    collector.handle({"id": "req", "type": "response", "command": "prompt", "success": True})
    collector.handle({"type": "agent_start"})
    collector.handle(
        {
            "type": "message_update",
            "assistantMessageEvent": {"type": "text_delta", "delta": "hello"},
        }
    )
    collector.handle(
        {
            "type": "message_update",
            "assistantMessageEvent": {"type": "text_delta", "delta": " world"},
        }
    )
    collector.handle({"type": "agent_end"})

    assert collector.ready is True
    assert collector.completed is True
    assert collector.success is True
    assert collector.output == "hello world"


def test_local_only_prompt_response_completes_without_agent_end():
    collector = OmpRpcEventCollector()

    collector.handle({"type": "ready"})
    collector.handle(
        {
            "id": "req",
            "type": "response",
            "command": "prompt",
            "success": True,
            "data": {"agentInvoked": False},
        }
    )

    assert collector.completed is True
    assert collector.success is True


def test_error_response_marks_failure():
    collector = OmpRpcEventCollector()

    collector.handle({"type": "ready"})
    collector.handle(
        {
            "id": "req",
            "type": "response",
            "command": "prompt",
            "success": False,
            "error": "Model not found",
        }
    )

    assert collector.completed is True
    assert collector.success is False
    assert "Model not found" in collector.output
```

- [ ] **Step 3: Run failing test**

Run:

```bash
uv run adws/adw_tests/test_omp_runner.py
```

Expected before implementation:

```text
ModuleNotFoundError: No module named 'adw_modules.omp_runner'
```

- [ ] **Step 4: Implement OMP RPC event collector and runner skeleton**

Create `adws/adw_modules/omp_runner.py`:

```python
"""OMP RPC runner for ADW agent execution."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .data_types import AgentPromptRequest, AgentPromptResponse, RetryCode
from .utils import get_safe_subprocess_env


@dataclass
class OmpRpcEventCollector:
    ready: bool = False
    completed: bool = False
    success: bool = False
    output_parts: list[str] = field(default_factory=list)
    error: Optional[str] = None
    session_id: Optional[str] = None

    @property
    def output(self) -> str:
        if self.error:
            return self.error
        return "".join(self.output_parts).strip()

    def handle(self, event: Dict[str, Any]) -> None:
        event_type = event.get("type")

        if event_type == "ready":
            self.ready = True
            return

        if event_type == "response" and event.get("command") == "prompt":
            if not event.get("success", False):
                self.success = False
                self.completed = True
                self.error = event.get("error", "OMP prompt failed")
                return

            data = event.get("data") or {}
            if data.get("agentInvoked") is False:
                self.success = True
                self.completed = True
            return

        if event_type == "get_last_assistant_text" and event.get("success"):
            data = event.get("data") or {}
            text = data.get("text") or data.get("output")
            if text:
                self.output_parts = [str(text)]
            return

        if event_type == "message_update":
            assistant_event = event.get("assistantMessageEvent") or {}
            if assistant_event.get("type") == "text_delta":
                self.output_parts.append(str(assistant_event.get("delta", "")))
            return

        if event_type == "agent_end":
            self.success = True
            self.completed = True
            message = event.get("message") or {}
            session_id = event.get("sessionId") or message.get("sessionId")
            if session_id:
                self.session_id = str(session_id)
            return


def get_omp_path() -> str:
    return os.getenv("OMP_PATH", "omp")


def build_omp_command(request: AgentPromptRequest) -> list[str]:
    cmd = [get_omp_path(), "--mode", "rpc"]
    if request.model:
        cmd.extend(["--model", request.model])
    if request.permission_mode == "yolo":
        cmd.append("--yolo")
    elif request.permission_mode == "write":
        cmd.extend(["--approval-mode", "write"])
    return cmd


def run_omp_rpc(request: AgentPromptRequest, timeout_seconds: int = 1800) -> AgentPromptResponse:
    cmd = build_omp_command(request)
    env = get_safe_subprocess_env()

    started = time.time()
    collector = OmpRpcEventCollector()

    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=request.working_dir,
        bufsize=1,
    )

    assert process.stdin is not None
    assert process.stdout is not None

    try:
        while not collector.ready:
            if time.time() - started > 30:
                raise TimeoutError("Timed out waiting for OMP RPC ready frame")
            line = process.stdout.readline()
            if not line:
                raise RuntimeError("OMP RPC exited before ready frame")
            collector.handle(json.loads(line))

        prompt_frame = {
            "id": f"adw_{request.adw_id}_{request.agent_name}",
            "type": "prompt",
            "message": request.prompt,
        }
        process.stdin.write(json.dumps(prompt_frame) + "\n")
        process.stdin.flush()

        while not collector.completed:
            if time.time() - started > timeout_seconds:
                raise TimeoutError(f"OMP RPC timed out after {timeout_seconds} seconds")
            line = process.stdout.readline()
            if not line:
                break
            collector.handle(json.loads(line))

        return AgentPromptResponse(
            output=collector.output,
            success=collector.success,
            session_id=collector.session_id,
            retry_code=RetryCode.NONE if collector.success else RetryCode.EXECUTION_ERROR,
        )
    except Exception as e:
        return AgentPromptResponse(
            output=f"Error executing OMP RPC: {e}",
            success=False,
            session_id=None,
            retry_code=RetryCode.EXECUTION_ERROR,
        )
    finally:
        try:
            process.terminate()
        except Exception:
            pass
```

- [ ] **Step 5: Run runner tests**

Run:

```bash
uv run adws/adw_tests/test_omp_runner.py
```

Expected:

```text
all assertions pass and process exits 0
```

---

## Task 3: Route `execute_template()` through OMP while preserving ADW call sites

**Files:**
- Modify: `adws/adw_modules/agent.py`
- Modify: `adws/adw_modules/workflow_ops.py` only if import/type errors require it
- Test: `adws/adw_tests/test_agent_runtime.py`

- [ ] **Step 1: Write compatibility tests for `execute_template()` prompt construction**

Create `adws/adw_tests/test_agent_runtime.py`:

```python
#!/usr/bin/env -S uv run
# /// script
# dependencies = ["pydantic", "pyyaml"]
# ///

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adw_modules.agent import build_prompt_from_template_request
from adw_modules.data_types import AgentTemplateRequest


def test_build_prompt_from_template_request_preserves_slash_command():
    request = AgentTemplateRequest(
        agent_name="tester",
        slash_command="/implement",
        args=["specs/issue-1.md"],
        adw_id="abc12345",
        working_dir="/tmp/worktree",
    )

    assert build_prompt_from_template_request(request) == "/implement specs/issue-1.md"


def test_build_prompt_quotes_are_not_added_by_runtime():
    request = AgentTemplateRequest(
        agent_name="tester",
        slash_command="/classify_adw",
        args=["adw_plan_build_iso model_set heavy"],
        adw_id="abc12345",
    )

    assert build_prompt_from_template_request(request) == "/classify_adw adw_plan_build_iso model_set heavy"
```

- [ ] **Step 2: Run failing test**

Run:

```bash
uv run adws/adw_tests/test_agent_runtime.py
```

Expected before implementation:

```text
ImportError: cannot import name 'build_prompt_from_template_request'
```

- [ ] **Step 3: Replace Claude internals in `agent.py` with OMP delegation**

Modify `adws/adw_modules/agent.py` so it keeps these public functions:

```python
def save_prompt(prompt: str, adw_id: str, agent_name: str = "ops") -> None: ...
def build_prompt_from_template_request(request: AgentTemplateRequest) -> str: ...
def prompt_agent_with_retry(request: AgentPromptRequest, max_retries: int = 3, retry_delays: list[int] | None = None) -> AgentPromptResponse: ...
def execute_template(request: AgentTemplateRequest) -> AgentPromptResponse: ...
```

Implementation shape:

```python
def build_prompt_from_template_request(request: AgentTemplateRequest) -> str:
    return f"{request.slash_command} {' '.join(request.args)}".strip()


def prompt_agent_with_retry(
    request: AgentPromptRequest,
    max_retries: int = 3,
    retry_delays: list[int] | None = None,
) -> AgentPromptResponse:
    if retry_delays is None:
        retry_delays = [1, 3, 5]

    last_response = None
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
```

Keep temporary aliases for older tests/scripts:

```python
prompt_claude_code = run_omp_rpc
prompt_claude_code_with_retry = prompt_agent_with_retry
```

Remove those aliases in a later cleanup task after tests are migrated.

- [ ] **Step 4: Run compatibility tests**

Run:

```bash
uv run adws/adw_tests/test_agent_runtime.py
uv run adws/adw_tests/test_omp_runner.py
uv run adws/adw_tests/test_model_profiles.py
```

Expected:

```text
all tests exit 0
```

---

## Task 4: Add OMP project config and command migration skeleton

**Files:**
- Create: `.omp/config.yml`
- Create: `.omp/commands/*.md`
- Create: `.omp/commands/e2e/*.md`
- Keep: `.claude/commands/*.md` unchanged in this task

- [ ] **Step 1: Create OMP config for Codex-auth model routing**

Create `.omp/config.yml`:

```yaml
modelRoles:
  default: openai-codex/gpt-5.3-codex
  smol: openai-codex/gpt-5.3-codex
  slow: openai-codex/gpt-5.3-codex
  plan: openai-codex/gpt-5.3-codex
  task: openai-codex/gpt-5.3-codex

# Keep ADW worktree execution safer than blanket yolo.
tools:
  approvalMode: write
  approval:
    bash: prompt
```

If `omp models` shows a different Codex-auth model id, update all `openai-codex/gpt-5.3-codex` entries and `adws/adw_model_profiles.yml` to the exact available selector.

- [ ] **Step 2: Copy commands from `.claude/commands` to `.omp/commands`**

Copy these files exactly first:

```text
.claude/commands/bug.md -> .omp/commands/bug.md
.claude/commands/chore.md -> .omp/commands/chore.md
.claude/commands/classify_adw.md -> .omp/commands/classify_adw.md
.claude/commands/classify_issue.md -> .omp/commands/classify_issue.md
.claude/commands/commit.md -> .omp/commands/commit.md
.claude/commands/document.md -> .omp/commands/document.md
.claude/commands/feature.md -> .omp/commands/feature.md
.claude/commands/generate_branch_name.md -> .omp/commands/generate_branch_name.md
.claude/commands/implement.md -> .omp/commands/implement.md
.claude/commands/install_worktree.md -> .omp/commands/install_worktree.md
.claude/commands/patch.md -> .omp/commands/patch.md
.claude/commands/pull_request.md -> .omp/commands/pull_request.md
.claude/commands/resolve_failed_e2e_test.md -> .omp/commands/resolve_failed_e2e_test.md
.claude/commands/resolve_failed_test.md -> .omp/commands/resolve_failed_test.md
.claude/commands/review.md -> .omp/commands/review.md
.claude/commands/test.md -> .omp/commands/test.md
.claude/commands/test_e2e.md -> .omp/commands/test_e2e.md
.claude/commands/track_agentic_kpis.md -> .omp/commands/track_agentic_kpis.md
```

Copy E2E command guides:

```text
.claude/commands/e2e/*.md -> .omp/commands/e2e/*.md
```

- [ ] **Step 3: Replace command-internal `.claude/commands` references**

In `.omp/commands/*.md`, replace:

```text
.claude/commands/
```

with:

```text
.omp/commands/
```

In `.omp/commands/review.md`, replace:

```text
Use the playwright mcp server commands to validate the work.
```

with:

```text
Use the browser automation tools available in the current OMP session to validate the work.
```

In `.omp/commands/pull_request.md`, replace:

```text
Don't mention Claude Code in the PR body - let the author get credit for this.
```

with:

```text
Don't mention the agent runtime in the PR body - let the author get credit for this.
```

- [ ] **Step 4: Verify no canonical OMP command points back to Claude command paths**

Run:

```bash
grep -R "\.claude/commands" .omp/commands
```

Expected:

```text
no output
```

---

## Task 5: Port safety hooks to OMP

**Files:**
- Create: `.omp/hooks/pre/safety.ts`
- Keep: `.claude/hooks/*.py` for Claude-user compatibility

- [ ] **Step 1: Create OMP tool-call safety hook**

Create `.omp/hooks/pre/safety.ts`:

```ts
import type { HookAPI } from "@oh-my-pi/pi-coding-agent/extensibility/hooks";

function isEnvPath(path: string): boolean {
  return path.includes(".env") && !path.endsWith(".env.sample");
}

function isDangerousRm(command: string): boolean {
  const normalized = command.toLowerCase().replace(/\s+/g, " ").trim();
  if (/\brm\s+.*-[a-z]*r[a-z]*f/.test(normalized)) return true;
  if (/\brm\s+.*-[a-z]*f[a-z]*r/.test(normalized)) return true;
  if (/\brm\s+.*--recursive\s+.*--force/.test(normalized)) return true;
  if (/\brm\s+.*--force\s+.*--recursive/.test(normalized)) return true;
  return false;
}

export default function (pi: HookAPI): void {
  pi.on("tool_call", async (event) => {
    const toolName = event.toolName;
    const input = event.input ?? {};

    if (toolName === "bash") {
      const command = String(input.command ?? "");
      if (isEnvPath(command)) {
        return { block: true, reason: "Access to .env files is blocked. Use .env.sample instead." };
      }
      if (isDangerousRm(command)) {
        return { block: true, reason: "Dangerous recursive rm command blocked by ADW safety policy." };
      }
    }

    if (["read", "edit", "write"].includes(toolName)) {
      const path = String(input.path ?? input.file_path ?? "");
      if (isEnvPath(path)) {
        return { block: true, reason: "Access to .env files is blocked. Use .env.sample instead." };
      }
    }
  });
}
```

- [ ] **Step 2: Verify hook syntax with TypeScript-aware editor or OMP startup**

Run a harmless OMP startup check from the repo root:

```bash
omp --mode rpc
```

Expected first stdout line:

```json
{"type":"ready"}
```

Then close stdin or interrupt the process.

---

## Task 6: Update environment filtering and health checks

**Files:**
- Modify: `adws/adw_modules/utils.py`
- Modify: `adws/adw_tests/health_check.py`
- Modify: `.env.sample`

- [ ] **Step 1: Update `.env.sample`**

Replace the Anthropic-required block with:

```dotenv
# (REQUIRED) ADW Agent Runtime
# ADW uses OMP as the execution runtime. Set OMP_PATH only if `omp` is not on PATH.
OMP_PATH=omp

# (REQUIRED for Codex-auth model usage unless already logged in through OMP)
# Prefer OMP login/auth for openai-codex. If using env auth, provide the Codex OAuth token.
OPENAI_CODEX_OAUTH_TOKEN=

# (OPTIONAL) Direct OpenAI API fallback. Not required for Codex-auth mode.
OPENAI_API_KEY=

# (OPTIONAL) Anthropic fallback. Not required unless .omp/config.yml selects Anthropic models.
ANTHROPIC_API_KEY=
```

Keep GitHub, E2B, Cloudflare, and R2 sections.

Remove:

```dotenv
CLAUDE_CODE_PATH=claude
CLAUDE_BASH_MAINTAIN_PROJECT_WORKING_DIR=true
```

unless you intentionally keep a Claude compatibility section clearly marked optional.

- [ ] **Step 2: Update safe subprocess env**

Modify `get_safe_subprocess_env()` in `adws/adw_modules/utils.py` so it includes OMP/Codex variables:

```python
"OMP_PATH": os.getenv("OMP_PATH", "omp"),
"OPENAI_CODEX_OAUTH_TOKEN": os.getenv("OPENAI_CODEX_OAUTH_TOKEN"),
"OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
"PI_CODEX_WEBSOCKET": os.getenv("PI_CODEX_WEBSOCKET"),
"PI_CODEX_DEBUG": os.getenv("PI_CODEX_DEBUG"),
"PI_OPENAI_STATEFUL": os.getenv("PI_OPENAI_STATEFUL"),
```

Keep optional fallback provider vars:

```python
"ANTHROPIC_API_KEY": os.getenv("ANTHROPIC_API_KEY"),
"OPENROUTER_API_KEY": os.getenv("OPENROUTER_API_KEY"),
```

- [ ] **Step 3: Update required env validation**

Change `check_env_vars()` in `adws/adw_modules/utils.py` so the only hard requirement is OMP availability plus GitHub repository resolution handled elsewhere.

Do not require:

```python
ANTHROPIC_API_KEY
CLAUDE_CODE_PATH
OPENAI_API_KEY
```

Provider credential errors should come from OMP, because OMP knows whether auth is stored, env-backed, or broker-backed.

- [ ] **Step 4: Update health check**

In `adws/adw_tests/health_check.py`:

Rename:

```python
def check_claude_code() -> CheckResult:
```

to:

```python
def check_omp_runtime() -> CheckResult:
```

The check should run:

```python
subprocess.run([omp_path, "--version"], capture_output=True, text=True)
```

Then, only when `ADW_RUN_REAL_OMP_TESTS=1`, run a real prompt smoke through `run_omp_rpc()`.

- [ ] **Step 5: Verify health check**

Run:

```bash
uv run adws/adw_tests/health_check.py
```

Expected:

```text
health check no longer fails solely because ANTHROPIC_API_KEY is unset
```

---

## Task 7: Migrate tests from Claude model names to OMP/Codex profiles

**Files:**
- Modify: `adws/adw_tests/test_model_selection.py`
- Modify: `adws/adw_tests/test_agents.py`

- [ ] **Step 1: Replace `test_model_selection.py` expectations**

Remove hardcoded expectations:

```python
("/implement", "base", "sonnet")
("/implement", "heavy", "opus")
```

Replace with profile-based expectations:

```python
("/implement", "base", "openai-codex/gpt-5.3-codex")
("/implement", "heavy", "openai-codex/gpt-5.3-codex")
("/classify_issue", "base", "openai-codex/gpt-5.3-codex")
```

Use `resolve_model_for_command()` rather than `SLASH_COMMAND_MODEL_MAP`.

- [ ] **Step 2: Replace `test_agents.py` real Claude model loop**

Change:

```python
MODELS = ["opus", "sonnet"]
```

to:

```python
MODELS = ["openai-codex/gpt-5.3-codex"]
```

Gate real execution:

```python
if os.getenv("ADW_RUN_REAL_OMP_TESTS") != "1":
    print("Skipping real OMP agent test. Set ADW_RUN_REAL_OMP_TESTS=1 to enable.")
    return 0
```

- [ ] **Step 3: Run migrated tests**

Run:

```bash
uv run adws/adw_tests/test_model_profiles.py
uv run adws/adw_tests/test_model_selection.py
uv run adws/adw_tests/test_agents.py
```

Expected:

```text
tests pass without requiring Anthropic credentials; real OMP model call is skipped unless ADW_RUN_REAL_OMP_TESTS=1
```

---

## Task 8: Verify OMP/Codex integration with real runtime

**Files:**
- No source edits unless a prior task reveals exact model id mismatch

- [ ] **Step 1: Verify OMP sees Codex-auth models**

Run from repo root:

```bash
omp models find codex
```

Expected:

```text
at least one available openai-codex/... model is listed
```

If unavailable, authenticate through OMP:

```text
/login openai-codex
```

or set the Codex OAuth token expected by OMP:

```bash
export OPENAI_CODEX_OAUTH_TOKEN=...
```

- [ ] **Step 2: Update exact model ids if needed**

If OMP reports a model selector different from `openai-codex/gpt-5.3-codex`, update both files:

```text
.omp/config.yml
adws/adw_model_profiles.yml
```

Use the exact selector shown by OMP.

- [ ] **Step 3: Run a minimal ADW OMP smoke test**

Run:

```bash
ADW_RUN_REAL_OMP_TESTS=1 uv run adws/adw_tests/test_agents.py
```

Expected:

```text
OMP starts, model responds, process exits 0
```

- [ ] **Step 4: Run classify-only workflow smoke**

Use `extract_adw_info()` through a small temporary script or Python eval after implementation.

Input:

```text
please run adw_plan_build_iso model_set heavy
```

Expected parsed result:

```json
{
  "workflow_command": "adw_plan_build_iso",
  "model_set": "heavy"
}
```

---

## Task 9: Update ADW documentation

**Files:**
- Modify: `adws/README.md`

- [ ] **Step 1: Replace setup instructions**

Replace the Quick Start env section that currently requires Anthropic/Claude with:

```bash
export OMP_PATH="omp"  # Optional, defaults to omp on PATH

# Preferred for Codex-auth model usage. You can also authenticate through OMP directly.
export OPENAI_CODEX_OAUTH_TOKEN="..."

# Optional fallbacks only if your .omp/config.yml selects these providers.
export OPENAI_API_KEY="..."
export ANTHROPIC_API_KEY="..."

export GITHUB_PAT="ghp_..."  # Optional, otherwise ADW uses gh auth login
```

- [ ] **Step 2: Replace model selection section**

Replace `sonnet`/`opus` examples with:

```yaml
profiles:
  base:
    model: openai-codex/gpt-5.3-codex
  heavy:
    model: openai-codex/gpt-5.3-codex
```

Explain:

```text
Exact model IDs come from `omp models`. ADW maps model_set base/heavy to OMP model selectors in `adws/adw_model_profiles.yml`.
```

- [ ] **Step 3: Update output structure**

Replace:

```text
raw_output.jsonl # Claude Code session
```

with:

```text
raw_output.jsonl # OMP RPC event log / agent output
```

---

## Task 10: Cleanup Claude-specific names after OMP smoke passes

**Files:**
- Modify: `adws/adw_modules/agent.py`
- Modify: `adws/adw_modules/data_types.py`
- Modify: `adws/adw_tests/*`

- [ ] **Step 1: Remove compatibility aliases**

Remove:

```python
prompt_claude_code = run_omp_rpc
prompt_claude_code_with_retry = prompt_agent_with_retry
```

Update imports in tests and scripts to use:

```python
run_omp_rpc
prompt_agent_with_retry
```

- [ ] **Step 2: Rename Claude result type**

Remove or rename:

```python
ClaudeCodeResultMessage
```

Use OMP RPC event collector types instead.

- [ ] **Step 3: Grep for forbidden generic-layer terms**

Run:

```bash
grep -R "Claude Code\|CLAUDE_CODE_PATH\|sonnet\|opus\|prompt_claude_code" adws .omp .env.sample
```

Expected:

```text
Only historical docs or explicit optional Anthropic fallback text remains. No runtime dependency remains.
```

- [ ] **Step 4: Run final targeted verification**

Run:

```bash
uv run adws/adw_tests/test_model_profiles.py
uv run adws/adw_tests/test_omp_runner.py
uv run adws/adw_tests/test_agent_runtime.py
uv run adws/adw_tests/test_model_selection.py
uv run adws/adw_tests/health_check.py
```

Expected:

```text
all pass without ANTHROPIC_API_KEY and without CLAUDE_CODE_PATH
```

---

## Review checklist

- [ ] ADW no longer shells out to `claude`.
- [ ] ADW execution goes through `omp --mode rpc`.
- [ ] ADW does not require `ANTHROPIC_API_KEY` or `CLAUDE_CODE_PATH`.
- [ ] `model_set base/heavy` still works.
- [ ] Model selectors are OMP selectors and default to Codex-auth models.
- [ ] `.omp/commands` is canonical.
- [ ] `.claude/commands` is compatibility-only or unchanged for human Claude users.
- [ ] OMP safety hook blocks `.env` access and dangerous recursive delete commands.
- [ ] Real OMP/Codex smoke test is opt-in.

## Known gaps to resolve during execution

1. Exact Codex model selector must be confirmed with `omp models find codex` on the target machine.
2. If OMP cannot access Codex-auth models without `OPENAI_API_KEY`, the team must choose between OMP `/login openai-codex`, `OPENAI_CODEX_OAUTH_TOKEN`, or a direct Codex CLI adapter.
3. If `omp --mode rpc --model <selector>` uses a different flag name in the installed OMP version, adjust `build_omp_command()` after checking `omp --help`.
4. If OMP RPC `get_last_assistant_text` response shape differs from the docs, rely on streamed `message_update` text deltas first, then adapt parser tests.
