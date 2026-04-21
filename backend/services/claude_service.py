import asyncio
import logging
import os
import subprocess
from pathlib import Path

import anthropic

from config import settings
from prompts.v1 import get_system_prompt

logger = logging.getLogger(__name__)

STRUCTURED_OUTPUT_INSTRUCTIONS = """Return the final answer in two parts:

1. A normal Markdown report for humans.
2. Then append a machine-readable JSON block wrapped in exact tags:
<analysis_findings_json>
{
  "findings": [
    {
      "stable_key": "short-stable-identifier",
      "code_line_key": "path/to/file.ext:123",
      "title": "Short finding title",
      "severity": "critical|high|medium|low",
      "issue_type": "sql_injection|n_plus_one|xss|csrf|auth|validation|null_handling|race_condition|logic_bug|performance|memory|api_contract|style|architecture|maintainability|testing|other",
      "category": "security|bug|performance|style|architecture|maintainability|testing|other",
      "file": "path/to/file.ext",
      "line_start": 123,
      "line_end": 126,
      "status": "new|changed|unchanged",
      "summary": "Short explanation of the issue and why it matters"
    }
  ]
}
</analysis_findings_json>

Rules for the JSON block:
- JSON must be valid.
- Include only actionable findings, not summaries or praise.
- Use the same stable_key for the same issue across reruns.
- Prefer stable_key based on file + issue type + specific invariant, not on wording.
- code_line_key is required when a concrete file location exists and should look like "path/to/file.ext:line" or "path/to/file.ext:start-end".
- file is required for file-specific findings.
- issue_type is required and must use a stable canonical problem type such as sql_injection, n_plus_one, xss, validation, logic_bug, race_condition, architecture, maintainability.
- severity must be one of critical, high, medium, low.
- If there are no findings, return {"findings": []}.
- Keep the Markdown report free of the raw JSON except for the required tagged block at the end."""


class ClaudeService:
    def __init__(self):
        self.client = (
            anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
            if settings.anthropic_api_key
            else None
        )

    def get_architecture_report_path(self, local_path: str, run_id: int) -> Path:
        return Path(local_path) / ".ai-code-review" / f"architecture-report-run-{run_id}.md"

    def _build_architecture_prompt(
        self,
        repo_name: str,
        branch: str,
        prompt_version: str,
        previous_report_context: str | None = None,
    ) -> str:
        prompt_sections = [
            get_system_prompt("architecture", prompt_version),
            (
                "Repository under analysis will be available as a full local checkout. "
                "Traverse the codebase yourself and inspect the files you need."
            ),
            f"Repository: {repo_name}",
            f"Branch: {branch}",
            (
                "Important constraints:\n"
                "- Do not modify files.\n"
                "- Do not create commits.\n"
                "- Analyze the actual repository contents, not a truncated pasted context.\n"
                "- The final output must be Markdown with the required structured JSON block appended at the end."
            ),
            (
                "Reporting rules:\n"
                "- Treat any provided previous analysis as already-known history.\n"
                "- Do not repeat the same findings from previous runs.\n"
                "- Report only new findings, materially changed findings, or findings whose severity/status changed.\n"
                "- If there are no new or changed findings, say that explicitly and keep the answer brief."
            ),
            STRUCTURED_OUTPUT_INSTRUCTIONS,
        ]

        if previous_report_context:
            prompt_sections.append(previous_report_context)

        return "\n\n".join(prompt_sections)

    def _build_architecture_runner_command(
        self,
        repo_name: str,
        branch: str,
        repo_dir: str,
        prompt_file: Path,
        output_file: Path,
        model: str,
    ) -> list[str]:
        if os.name == "nt":
            script_path = settings.scripts_dir / "run_architecture_analysis.ps1"
            return [
                "powershell.exe",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-GitLabUrl",
                settings.gitlab_url,
                "-GitLabToken",
                settings.gitlab_token,
                "-RepoName",
                repo_name,
                "-Branch",
                branch,
                "-RepoDir",
                repo_dir,
                "-PromptFile",
                str(prompt_file),
                "-OutputFile",
                str(output_file),
                "-ClaudeCommand",
                settings.claude_cli_command,
                "-ClaudeModel",
                model,
                "-ClaudeExtraArgs",
                settings.claude_cli_extra_args,
            ]

        script_path = settings.scripts_dir / "run_architecture_analysis.sh"
        return [
            "bash",
            str(script_path),
            "--gitlab-url",
            settings.gitlab_url,
            "--gitlab-token",
            settings.gitlab_token,
            "--repo-name",
            repo_name,
            "--branch",
            branch,
            "--repo-dir",
            repo_dir,
            "--prompt-file",
            str(prompt_file),
            "--output-file",
            str(output_file),
            "--claude-command",
            settings.claude_cli_command,
            "--claude-model",
            model,
            "--claude-extra-args",
            settings.claude_cli_extra_args,
        ]

    def _run_architecture_runner_sync(self, command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
        )

    async def analyze_repository_architecture(
        self,
        run_id: int,
        local_path: str,
        repo_name: str,
        branch: str,
        model: str = "claude-sonnet-4-5",
        prompt_version: str = "v1",
        previous_report_context: str | None = None,
    ) -> str:
        runtime_dir = settings.resolved_analysis_runtime_path / "architecture" / f"run-{run_id}"
        runtime_dir.mkdir(parents=True, exist_ok=True)

        prompt_file = runtime_dir / "prompt.md"
        output_file = self.get_architecture_report_path(local_path, run_id)

        prompt_file.write_text(
            self._build_architecture_prompt(
                repo_name=repo_name,
                branch=branch,
                prompt_version=prompt_version,
                previous_report_context=previous_report_context,
            ),
            encoding="utf-8",
        )

        command = self._build_architecture_runner_command(
            repo_name=repo_name,
            branch=branch,
            repo_dir=local_path,
            prompt_file=prompt_file,
            output_file=output_file,
            model=model,
        )

        logger.info(
            "Starting architecture runner for %s on branch %s via %s",
            repo_name,
            branch,
            command[0],
        )

        try:
            completed = await asyncio.wait_for(
                asyncio.to_thread(self._run_architecture_runner_sync, command),
                timeout=settings.claude_cli_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise RuntimeError(
                f"Architecture runner timed out after {settings.claude_cli_timeout_seconds} seconds"
            ) from exc

        stdout_text = (completed.stdout or "").strip()
        stderr_text = (completed.stderr or "").strip()

        if completed.returncode != 0:
            details = stderr_text or stdout_text or "Unknown architecture runner failure"
            raise RuntimeError(details)

        if not output_file.exists():
            raise RuntimeError(
                f"Architecture runner finished without producing report file: {output_file}"
            )

        report = output_file.read_text(encoding="utf-8", errors="ignore").strip()
        if not report:
            raise RuntimeError(f"Architecture report file is empty: {output_file}")

        logger.info(
            "Architecture report saved to %s%s",
            output_file,
            f" (runner output: {stdout_text})" if stdout_text else "",
        )
        return report

    async def analyze(
        self,
        mode: str,
        context: str,
        model: str = "claude-sonnet-4-5",
        prompt_version: str = "v1",
        previous_report_context: str | None = None,
    ) -> str:
        """
        Analyze the given context using Claude API.

        Args:
            mode: Analysis mode ('architecture' or 'mr_review')
            context: The context to analyze (file tree, code, diff, etc.)
            model: Claude model to use
            prompt_version: Version of the system prompt

        Returns:
            Claude's analysis response
        """
        try:
            if not self.client:
                raise RuntimeError(
                    "Anthropic API key is not configured for API-based analysis"
                )

            combined_context = context
            if previous_report_context:
                combined_context = "\n\n".join(
                    [
                        context,
                        previous_report_context,
                        (
                            "## Reporting Rules\n"
                            "Do not repeat the same findings from the previous analysis baseline.\n"
                            "Return only new findings, materially changed findings, or changed severity/status."
                        ),
                    ]
                )

            max_context_size = 100_000
            if len(combined_context) > max_context_size:
                combined_context = (
                    combined_context[:max_context_size]
                    + "\n\n[CONTEXT TRUNCATED - REACHED SIZE LIMIT]"
                )
                logger.warning("Context truncated to %s characters", max_context_size)

            system_prompt = get_system_prompt(mode, prompt_version)
            system_prompt_parts = [system_prompt, STRUCTURED_OUTPUT_INSTRUCTIONS]
            if previous_report_context:
                system_prompt_parts.append(
                    "Use any previous analysis baseline as already-known findings history. "
                    "Do not repeat unchanged remarks."
                )
            system_prompt = "\n\n".join(system_prompt_parts)

            logger.info("Starting Claude API analysis with model %s, mode %s", model, mode)

            message = await self.client.messages.create(
                model=model,
                max_tokens=8192,
                system=system_prompt,
                messages=[
                    {
                        "role": "user",
                        "content": combined_context,
                    }
                ],
            )

            response_text = ""
            for content_block in message.content:
                if content_block.type == "text":
                    response_text += content_block.text

            logger.info(
                "Claude API analysis completed, response length: %s characters",
                len(response_text),
            )

            return response_text

        except Exception as e:
            logger.error("Failed to analyze with Claude API: %s", e)
            raise RuntimeError(f"Claude API error: {str(e)}")
