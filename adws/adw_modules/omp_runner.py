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
    """Collect OMP RPC events into a final ADW agent response."""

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
        return "".join(self.output_parts)

    def handle(self, event: Dict[str, Any]) -> None:
        event_type = event.get("type")

        if event_type == "ready":
            self.ready = True
            return

        if event_type == "response" and event.get("command") == "prompt":
            if not event.get("success", False):
                self.success = False
                self.completed = True
                self.error = str(event.get("error") or "OMP prompt failed")
                return

            self.success = True
            data = event.get("data") or {}
            if data.get("agentInvoked") is False or event.get("agentInvoked") is False:
                self.completed = True
            return

        if self._is_get_last_assistant_text_success(event):
            data = event.get("data") or {}
            text = data.get("text") or data.get("output") or event.get("text")
            if text is not None:
                self.output_parts = [str(text)]
            return

        if event_type in {"message_end", "turn_end"}:
            message = event.get("message") or {}
            error_message = message.get("errorMessage")
            if error_message or message.get("stopReason") == "error":
                self.success = False
                self.completed = True
                self.error = str(error_message or "OMP agent turn failed")
            return

        if event_type == "message_update":
            assistant_event = event.get("assistantMessageEvent") or {}
            if assistant_event.get("type") == "text_delta":
                self.output_parts.append(str(assistant_event.get("delta", "")))
            return

        if event_type == "agent_end":
            messages = event.get("messages") or []
            for ended_message in messages:
                error_message = ended_message.get("errorMessage")
                if error_message or ended_message.get("stopReason") == "error":
                    self.success = False
                    self.completed = True
                    self.error = str(error_message or "OMP agent turn failed")
                    return

            self.success = True
            self.completed = True
            message = event.get("message") or {}
            session_id = event.get("sessionId") or message.get("sessionId")
            if session_id:
                self.session_id = str(session_id)
            return

    @staticmethod
    def _is_get_last_assistant_text_success(event: Dict[str, Any]) -> bool:
        if not event.get("success", False):
            return False
        return event.get("type") == "get_last_assistant_text" or (
            event.get("type") == "response"
            and event.get("command") == "get_last_assistant_text"
        )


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


def run_omp_rpc(
    request: AgentPromptRequest, timeout_seconds: int = 1800
) -> AgentPromptResponse:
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
    except Exception as exc:
        return AgentPromptResponse(
            output=f"Error executing OMP RPC: {exc}",
            success=False,
            session_id=None,
            retry_code=RetryCode.EXECUTION_ERROR,
        )
    finally:
        try:
            process.terminate()
        except Exception:
            pass
