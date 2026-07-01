#!/usr/bin/env uv run
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "python-dotenv",
#     "pydantic",
# ]
# ///

"""
Health Check Script for ADW System

Usage:
uv run adws/health_check.py <issue_number>

This script performs comprehensive health checks:
1. Validates all required environment variables
2. Checks git repository configuration
3. Tests OMP runtime functionality
4. Returns structured results
"""

import os
import sys
import subprocess
from typing import Dict, List, Optional, Any
from datetime import datetime
import argparse
import re

from dotenv import load_dotenv
from pydantic import BaseModel

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import git repo functions from github module
from adw_modules.data_types import AgentPromptRequest
from adw_modules.github import get_repo_url, extract_repo_path, make_issue_comment
from adw_modules.omp_runner import run_omp_rpc
from adw_modules.utils import get_safe_subprocess_env

# Load environment variables
load_dotenv()


class CheckResult(BaseModel):
    """Individual check result."""

    success: bool
    error: Optional[str] = None
    warning: Optional[str] = None
    details: Dict[str, Any] = {}


class HealthCheckResult(BaseModel):
    """Structure for health check results."""

    success: bool
    timestamp: str
    checks: Dict[str, CheckResult]
    warnings: List[str] = []
    errors: List[str] = []



def sanitize_repo_url(repo_url: str) -> str:
    """Hide credentials embedded in git remote URLs before printing health output."""
    return re.sub(r"(https?://)[^/@]+@", r"\1<credentials>@", repo_url)

def check_env_vars() -> CheckResult:
    """Report environment variables without enforcing provider credentials."""
    optional_vars = {
        "OMP_PATH": "(Optional) OMP runtime path - defaults to 'omp' on PATH",
        "OPENAI_CODEX_OAUTH_TOKEN": "(Optional) Codex OAuth token for OMP",
        "OPENAI_API_KEY": "(Optional) OpenAI API fallback for OMP",
        "ANTHROPIC_API_KEY": "(Optional) Anthropic API fallback for OMP",
        "OPENROUTER_API_KEY": "(Optional) OpenRouter API fallback for OMP",
        "PI_CODEX_WEBSOCKET": "(Optional) Enable/use Codex websocket transport",
        "PI_CODEX_DEBUG": "(Optional) Enable Codex debug logging",
        "PI_OPENAI_STATEFUL": "(Optional) Enable stateful OpenAI behavior",
        "GITHUB_PAT": "(Optional) GitHub Personal Access Token for overriding 'gh auth login'",
        "E2B_API_KEY": "(Optional) E2B API Key for sandbox environments",
        "CLOUDFLARED_TUNNEL_TOKEN": "(Optional) Cloudflare tunnel token for webhook exposure",
        "CLOUDFLARE_ACCOUNT_ID": "(Optional) Cloudflare account ID for R2 screenshot uploads",
        "CLOUDFLARE_R2_ACCESS_KEY_ID": "(Optional) R2 access key ID for screenshot uploads",
        "CLOUDFLARE_R2_SECRET_ACCESS_KEY": "(Optional) R2 secret access key for screenshot uploads",
        "CLOUDFLARE_R2_BUCKET_NAME": "(Optional) R2 bucket name for screenshot storage",
        "CLOUDFLARE_R2_PUBLIC_DOMAIN": "(Optional) Custom domain for public R2 access",
    }

    missing_optional = [
        f"{var} ({desc})" for var, desc in optional_vars.items() if not os.getenv(var)
    ]

    return CheckResult(
        success=True,
        details={
            "missing_required": [],
            "missing_optional": missing_optional,
            "omp_path": os.getenv("OMP_PATH", "omp"),
            "real_omp_tests": os.getenv("ADW_RUN_REAL_OMP_TESTS") == "1",
        },
    )


def check_git_repo() -> CheckResult:
    """Check git repository configuration using github module."""
    try:
        # Get repo URL using the github module function
        repo_url = get_repo_url()
        safe_repo_url = sanitize_repo_url(repo_url)
        repo_path = extract_repo_path(safe_repo_url)

        # Check if still using disler's repo
        is_disler_repo = "disler" in repo_path.lower()

        return CheckResult(
            success=True,
            warning=(
                "Repository still points to 'disler'. Please update to your own GitHub repository."
                if is_disler_repo
                else None
            ),
            details={
                "repo_url": safe_repo_url,
                "repo_path": repo_path,
                "is_disler_repo": is_disler_repo,
            },
        )
    except ValueError as e:
        return CheckResult(success=False, error=str(e))


def check_omp_runtime() -> CheckResult:
    """Test OMP runtime availability and optionally run a real RPC prompt."""
    omp_path = os.getenv("OMP_PATH", "omp")
    env = get_safe_subprocess_env()

    try:
        version_result = subprocess.run(
            [omp_path, "--version"], capture_output=True, text=True, env=env
        )
        if version_result.returncode != 0:
            return CheckResult(
                success=False,
                error=f"OMP runtime not functional at '{omp_path}': {version_result.stderr}",
            )
    except FileNotFoundError:
        return CheckResult(
            success=False,
            error=f"OMP runtime not found at '{omp_path}'. Install OMP or set OMP_PATH correctly.",
        )
    except OSError as e:
        return CheckResult(
            success=False,
            error=f"OMP runtime at '{omp_path}' could not be executed: {e}",
        )

    version = (version_result.stdout or version_result.stderr).strip()
    details = {
        "omp_path": omp_path,
        "version": version,
        "real_prompt_test": os.getenv("ADW_RUN_REAL_OMP_TESTS") == "1",
    }

    if os.getenv("ADW_RUN_REAL_OMP_TESTS") != "1":
        details["prompt_skipped_reason"] = (
            "Set ADW_RUN_REAL_OMP_TESTS=1 to run an OMP RPC prompt smoke test"
        )
        return CheckResult(success=True, details=details)

    try:
        response = run_omp_rpc(
            AgentPromptRequest(
                prompt="What is 2+2? Just respond with the number, nothing else.",
                adw_id="health_check",
                agent_name="omp_runtime",
                output_file=os.devnull,
                working_dir=os.getcwd(),
            ),
            timeout_seconds=60,
        )
        response_text = response.output or ""
        details.update(
            {
                "test_passed": response.success and "4" in response_text,
                "response": response_text[:100] if response_text else "No response",
            }
        )
        return CheckResult(
            success=response.success,
            error=None if response.success else response.output,
            details=details,
        )
    except TimeoutError:
        return CheckResult(
            success=False,
            error="OMP RPC test timed out after 60 seconds",
            details=details,
        )
    except Exception as e:
        return CheckResult(
            success=False,
            error=f"OMP RPC test error: {str(e)}",
            details=details,
        )


def check_github_cli() -> CheckResult:
    """Report GitHub CLI availability without blocking local OMP health checks."""
    try:
        # Check if gh is installed
        result = subprocess.run(["gh", "--version"], capture_output=True, text=True)
        if result.returncode != 0:
            return CheckResult(
                success=True,
                warning="GitHub CLI (gh) is not installed; GitHub-backed workflows will fail until installed.",
                details={"installed": False, "authenticated": False},
            )

        # Check authentication status with filtered environment
        env = get_safe_subprocess_env()

        result = subprocess.run(
            ["gh", "auth", "status"], capture_output=True, text=True, env=env
        )

        authenticated = result.returncode == 0

        return CheckResult(
            success=True,
            warning="GitHub CLI not authenticated" if not authenticated else None,
            details={"installed": True, "authenticated": authenticated},
        )

    except FileNotFoundError:
        return CheckResult(
            success=True,
            warning="GitHub CLI (gh) is not installed. Install with: brew install gh",
            details={"installed": False, "authenticated": False},
        )


def run_health_check() -> HealthCheckResult:
    """Run all health checks and return results."""
    result = HealthCheckResult(
        success=True, timestamp=datetime.now().isoformat(), checks={}
    )

    # Check environment variables
    env_check = check_env_vars()
    result.checks["environment"] = env_check
    if not env_check.success:
        result.success = False
        if env_check.error:
            result.errors.append(env_check.error)
        # Add specific missing vars to errors
        missing_required = env_check.details.get("missing_required", [])
        result.errors.extend(
            [f"Missing required env var: {var}" for var in missing_required]
        )
    # Don't add warnings for optional env vars - they're optional!

    # Check git repository
    git_check = check_git_repo()
    result.checks["git_repository"] = git_check
    if not git_check.success:
        result.success = False
        if git_check.error:
            result.errors.append(git_check.error)
    elif git_check.warning:
        result.warnings.append(git_check.warning)

    # Check GitHub CLI
    gh_check = check_github_cli()
    result.checks["github_cli"] = gh_check
    if gh_check.warning:
        result.warnings.append(gh_check.warning)

    # Check OMP runtime. Real prompt smoke tests are opt-in because they require
    # provider credentials and may spend tokens.
    omp_check = check_omp_runtime()
    result.checks["omp_runtime"] = omp_check
    if not omp_check.success:
        result.success = False
        if omp_check.error:
            result.errors.append(omp_check.error)

    return result


def main():
    """Main entry point."""
    # Parse command line arguments
    parser = argparse.ArgumentParser(description="ADW System Health Check")
    parser.add_argument(
        "issue_number",
        nargs="?",
        help="Optional GitHub issue number to post results to",
    )
    args = parser.parse_args()

    print("🏥 Running ADW System Health Check...\n")

    result = run_health_check()

    # Print summary
    print(
        f"{'✅' if result.success else '❌'} Overall Status: {'HEALTHY' if result.success else 'UNHEALTHY'}"
    )
    print(f"📅 Timestamp: {result.timestamp}\n")

    # Print detailed results
    print("📋 Check Results:")
    print("-" * 50)

    for check_name, check_result in result.checks.items():
        status = "✅" if check_result.success else "❌"
        print(f"\n{status} {check_name.replace('_', ' ').title()}:")

        # Print check-specific details
        for key, value in check_result.details.items():
            if value is not None and key not in [
                "missing_required",
                "missing_optional",
            ]:
                print(f"   {key}: {value}")

        if check_result.error:
            print(f"   ❌ Error: {check_result.error}")
        if check_result.warning:
            print(f"   ⚠️  Warning: {check_result.warning}")

    # Print warnings
    if result.warnings:
        print("\n⚠️  Warnings:")
        for warning in result.warnings:
            print(f"   - {warning}")

    # Print errors
    if result.errors:
        print("\n❌ Errors:")
        for error in result.errors:
            print(f"   - {error}")

    # Print next steps
    if not result.success:
        print("\n📝 Next Steps:")
        if any("OMP runtime" in e for e in result.errors):
            print("   1. Install OMP or set OMP_PATH in your .env file")
        if any("GITHUB_PAT" in e for e in result.errors):
            print("   2. Set GITHUB_PAT in your .env file")
        if any("GitHub CLI" in e for e in result.errors):
            print("   3. Install GitHub CLI: brew install gh")
            print("   4. Authenticate: gh auth login")
        if any("disler" in w for w in result.warnings):
            print(
                "   5. Fork/clone the repository and update git remote to your own repo"
            )

    # If issue number provided, post comment
    if args.issue_number:
        print(f"\n📤 Posting health check results to issue #{args.issue_number}...")
        status_emoji = "✅" if result.success else "❌"
        comment = f"{status_emoji} Health check completed: {'HEALTHY' if result.success else 'UNHEALTHY'}"
        try:
            make_issue_comment(args.issue_number, comment)
            print(f"✅ Posted health check comment to issue #{args.issue_number}")
        except Exception as e:
            print(f"❌ Failed to post comment: {e}")

    # Return appropriate exit code
    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    main()
