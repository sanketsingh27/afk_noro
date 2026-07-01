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
    collector.handle({"type": "agent_end", "sessionId": "session-1"})

    assert collector.ready is True
    assert collector.completed is True
    assert collector.success is True
    assert collector.output == "hello world"
    assert collector.session_id == "session-1"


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


def test_agent_end_with_model_error_marks_failure():
    collector = OmpRpcEventCollector()

    collector.handle({"type": "ready"})
    collector.handle({"id": "req", "type": "response", "command": "prompt", "success": True})
    collector.handle(
        {
            "type": "agent_end",
            "messages": [
                {
                    "role": "assistant",
                    "stopReason": "error",
                    "errorMessage": "model unsupported",
                }
            ],
        }
    )

    assert collector.completed is True
    assert collector.success is False
    assert "model unsupported" in collector.output


def test_get_last_assistant_text_replaces_streamed_text():
    collector = OmpRpcEventCollector()

    collector.handle(
        {
            "type": "message_update",
            "assistantMessageEvent": {"type": "text_delta", "delta": "partial"},
        }
    )
    collector.handle(
        {
            "id": "last",
            "type": "response",
            "command": "get_last_assistant_text",
            "success": True,
            "data": {"text": "final text"},
        }
    )

    assert collector.output == "final text"


def main() -> int:
    test_collects_final_text_from_message_updates_and_agent_end()
    test_local_only_prompt_response_completes_without_agent_end()
    test_error_response_marks_failure()
    test_agent_end_with_model_error_marks_failure()
    test_get_last_assistant_text_replaces_streamed_text()
    print("OMP runner tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
