import asyncio
import logging
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List
from urllib.parse import quote

import httpx

from config import settings

logger = logging.getLogger(__name__)


@dataclass
class MergeRequestBranchInfo:
    source_branch: str
    target_branch: str


class GitService:
    def __init__(self):
        self.gitlab_url = settings.gitlab_url
        self.gitlab_token = settings.gitlab_token
        self.repos_base_path = settings.resolved_repos_base_path

    def _sanitize_segment(self, value: str) -> str:
        sanitized = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
        sanitized = sanitized.strip(".-")
        return sanitized or "default"

    def build_managed_repo_path(
        self,
        repo_name: str,
        branch: str,
        mode: str,
        run_id: int | None = None,
    ) -> str:
        repo_parts = [
            self._sanitize_segment(part)
            for part in repo_name.replace("\\", "/").split("/")
            if part.strip()
        ]
        if not repo_parts:
            repo_parts = ["repository"]

        branch_part = self._sanitize_segment(branch or "main")
        base_path = self.repos_base_path / mode / Path(*repo_parts) / branch_part

        if run_id is not None:
            base_path = base_path / f"run-{run_id}"

        return str(base_path.resolve())

    def _run_git_command_sync(self, command: List[str], cwd: str = None) -> str:
        # Set up environment with GitLab token
        env = os.environ.copy()
        env["GIT_ASKPASS"] = "echo"
        env["GIT_USERNAME"] = "oauth2"
        env["GIT_PASSWORD"] = self.gitlab_token

        completed = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
        )

        if completed.returncode != 0:
            error_msg = (
                f"Git command failed: {' '.join(command)}\n"
                f"Error: {(completed.stderr or completed.stdout).strip()}"
            )
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        return completed.stdout

    async def _run_git_command(self, command: List[str], cwd: str = None) -> str:
        """Run git command and return output."""
        try:
            return await asyncio.to_thread(self._run_git_command_sync, command, cwd)
        except Exception as e:
            logger.error(f"Failed to run git command {command}: {e}")
            raise

    async def ensure_repo(self, local_path: str, repo_name: str, branch: str) -> None:
        """
        Ensure repository exists locally and is up to date.
        If local_path doesn't exist - clone from GitLab.
        If exists - fetch and pull.
        Then checkout the required branch.
        """
        local_path_obj = Path(local_path)
        
        try:
            if not local_path_obj.exists():
                logger.info(f"Cloning repository {repo_name} to {local_path}")
                
                # Create parent directory
                local_path_obj.parent.mkdir(parents=True, exist_ok=True)
                
                # Build clone URL with token
                clone_url = f"{self.gitlab_url}/{repo_name}.git"
                if not clone_url.startswith("http"):
                    clone_url = f"https://oauth2:{self.gitlab_token}@{self.gitlab_url.replace('https://', '').replace('http://', '')}/{repo_name}.git"
                else:
                    clone_url = clone_url.replace("://", f"://oauth2:{self.gitlab_token}@")
                
                await self._run_git_command([
                    "git", "clone", clone_url, str(local_path_obj)
                ])
            else:
                logger.info(f"Repository exists at {local_path}, updating...")
                
                # Fetch latest changes
                await self._run_git_command(["git", "fetch", "origin"], cwd=str(local_path_obj))
            
            # Checkout the required branch
            logger.info(f"Checking out branch {branch}")
            try:
                # Try to checkout existing branch
                await self._run_git_command(["git", "checkout", branch], cwd=str(local_path_obj))
            except RuntimeError:
                # Branch might not exist locally, try to create from origin
                await self._run_git_command([
                    "git", "checkout", "-b", branch, f"origin/{branch}"
                ], cwd=str(local_path_obj))
            
            # Pull latest changes
            await self._run_git_command(["git", "pull", "origin", branch], cwd=str(local_path_obj))
            
            logger.info(f"Repository {repo_name} is ready at {local_path} on branch {branch}")
            
        except Exception as e:
            logger.error(f"Failed to ensure repository {repo_name}: {e}")
            raise

    async def get_merge_request_branches(
        self,
        repo_name: str,
        mr_iid: str,
        project_id: str | None = None,
    ) -> MergeRequestBranchInfo:
        project_ref = (project_id or repo_name).strip()
        if not project_ref:
            raise RuntimeError("project_id or repo_name is required to resolve merge request branches")

        encoded_project = quote(project_ref, safe="")
        api_base = self.gitlab_url.rstrip("/")
        url = f"{api_base}/api/v4/projects/{encoded_project}/merge_requests/{mr_iid}"

        headers = {"PRIVATE-TOKEN": self.gitlab_token}

        logger.info("Resolving MR branches from GitLab API: project=%s mr_iid=%s", project_ref, mr_iid)

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url, headers=headers)

        if response.status_code != 200:
            raise RuntimeError(
                f"Failed to fetch MR metadata from GitLab API ({response.status_code}): {response.text}"
            )

        payload = response.json()
        source_branch = payload.get("source_branch")
        target_branch = payload.get("target_branch")

        if not source_branch or not target_branch:
            raise RuntimeError("GitLab MR metadata did not include source_branch/target_branch")

        logger.info(
            "Resolved MR branches: source=%s target=%s for %s!%s",
            source_branch,
            target_branch,
            repo_name,
            mr_iid,
        )

        return MergeRequestBranchInfo(
            source_branch=source_branch,
            target_branch=target_branch,
        )

    async def get_file_tree(self, local_path: str, max_files: int = 200) -> str:
        """
        Return file tree of the repository.
        Exclude: .git, node_modules, __pycache__, *.pyc, etc.
        Limit to max_files.
        """
        try:
            local_path_obj = Path(local_path)
            if not local_path_obj.exists():
                raise RuntimeError(f"Repository path does not exist: {local_path}")
            
            # Get all files using git ls-files to respect .gitignore
            output = await self._run_git_command(["git", "ls-files"], cwd=local_path)
            
            files = []
            exclude_patterns = {
                ".git", "node_modules", "__pycache__", ".pytest_cache",
                "venv", "env", ".env", "dist", "build", ".next",
                ".nuxt", "coverage", ".coverage", "*.pyc", "*.pyo",
                "*.pyd", ".DS_Store", "Thumbs.db", "*.log"
            }
            
            for line in output.strip().split('\n'):
                if not line:
                    continue
                
                # Check if file should be excluded
                should_exclude = False
                for pattern in exclude_patterns:
                    if pattern in line or line.endswith(pattern.replace("*", "")):
                        should_exclude = True
                        break
                
                if not should_exclude:
                    files.append(line)
                
                if len(files) >= max_files:
                    break
            
            return '\n'.join(files[:max_files])
            
        except Exception as e:
            logger.error(f"Failed to get file tree for {local_path}: {e}")
            raise

    async def get_key_files_content(self, local_path: str) -> str:
        """
        Read content of key files for architectural analysis.
        Returns content as a single string with file separators.
        """
        try:
            local_path_obj = Path(local_path)
            if not local_path_obj.exists():
                raise RuntimeError(f"Repository path does not exist: {local_path}")
            
            key_files = [
                "README.md", "README.rst", "README.txt", "readme.md",
                "requirements.txt", "pyproject.toml", "setup.py",
                "package.json", "package-lock.json", "yarn.lock",
                "go.mod", "go.sum", "Cargo.toml", "Cargo.lock",
                "docker-compose.yml", "docker-compose.yaml",
                "Dockerfile", "Makefile", "CMakeLists.txt"
            ]
            
            content_parts = []
            total_size = 0
            max_total_size = 80_000
            
            # First, add key configuration files
            for filename in key_files:
                file_path = local_path_obj / filename
                if file_path.exists() and file_path.is_file():
                    try:
                        file_content = file_path.read_text(encoding='utf-8', errors='ignore')
                        if total_size + len(file_content) > max_total_size:
                            break
                        
                        content_parts.append(f"=== {filename} ===")
                        content_parts.append(file_content)
                        content_parts.append("")
                        total_size += len(file_content)
                        
                    except Exception as e:
                        logger.warning(f"Could not read {filename}: {e}")
            
            # Add MD files from prompts/ directory if it exists
            prompts_dir = local_path_obj / "prompts"
            if prompts_dir.exists() and prompts_dir.is_dir():
                for md_file in prompts_dir.glob("*.md"):
                    if total_size >= max_total_size:
                        break
                    
                    try:
                        file_content = md_file.read_text(encoding='utf-8', errors='ignore')
                        if total_size + len(file_content) > max_total_size:
                            break
                        
                        content_parts.append(f"=== prompts/{md_file.name} ===")
                        content_parts.append(file_content)
                        content_parts.append("")
                        total_size += len(file_content)
                        
                    except Exception as e:
                        logger.warning(f"Could not read prompts/{md_file.name}: {e}")
            
            # Then, add some key source files from root
            source_extensions = ['.py', '.go', '.ts', '.js', '.java', '.cpp', '.c', '.h']
            source_files_added = 0
            max_source_files = 5
            
            for file_path in local_path_obj.iterdir():
                if (source_files_added >= max_source_files or 
                    total_size >= max_total_size):
                    break
                
                if (file_path.is_file() and 
                    file_path.suffix in source_extensions and
                    not file_path.name.startswith('.')):
                    
                    try:
                        file_content = file_path.read_text(encoding='utf-8', errors='ignore')
                        if total_size + len(file_content) > max_total_size:
                            break
                        
                        content_parts.append(f"=== {file_path.name} ===")
                        content_parts.append(file_content)
                        content_parts.append("")
                        total_size += len(file_content)
                        source_files_added += 1
                        
                    except Exception as e:
                        logger.warning(f"Could not read {file_path.name}: {e}")
            
            result = '\n'.join(content_parts)
            
            if len(result) > max_total_size:
                result = result[:max_total_size] + "\n\n[CONTENT TRUNCATED - REACHED SIZE LIMIT]"
                logger.warning(f"Key files content truncated to {max_total_size} characters")
            
            return result
            
        except Exception as e:
            logger.error(f"Failed to get key files content for {local_path}: {e}")
            raise

    async def get_mr_diff(self, local_path: str, branch: str, base_branch: str = "develop") -> str:
        """
        Get git diff between branch and base_branch.
        Limit output to 60,000 characters.
        """
        try:
            local_path_obj = Path(local_path)
            if not local_path_obj.exists():
                raise RuntimeError(f"Repository path does not exist: {local_path}")
            
            # Get diff between branches
            diff_output = await self._run_git_command([
                "git", "diff", f"origin/{base_branch}...{branch}"
            ], cwd=str(local_path_obj))
            
            max_diff_size = 60_000
            if len(diff_output) > max_diff_size:
                diff_output = diff_output[:max_diff_size] + "\n\n[DIFF TRUNCATED - REACHED SIZE LIMIT]"
                logger.warning(f"MR diff truncated to {max_diff_size} characters")
            
            logger.info(
                "Collected MR diff for %s against %s (%s characters)",
                branch,
                base_branch,
                len(diff_output),
            )

            return diff_output
            
        except Exception as e:
            logger.error(f"Failed to get MR diff for {local_path}: {e}")
            raise
