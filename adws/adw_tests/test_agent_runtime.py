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

    assert (
        build_prompt_from_template_request(request)
        == "/classify_adw adw_plan_build_iso model_set heavy"
    )


def main() -> int:
    test_build_prompt_from_template_request_preserves_slash_command()
    test_build_prompt_quotes_are_not_added_by_runtime()
    print("agent runtime tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
