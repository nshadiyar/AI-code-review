import logging
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from models import AnalysisRun, RunStatus
from services.git_service import GitService
from services.claude_service import ClaudeService

logger = logging.getLogger(__name__)


class Analyzer:
    def __init__(self):
        self.git_service = GitService()
        self.claude_service = ClaudeService()

    async def run(self, run_id: int, db: AsyncSession) -> None:
        """
        Execute analysis for the given run ID.
        
        1. Load AnalysisRun from DB
        2. Set status to running
        3. Prepare repository
        4. Resolve repository workspace
        5. Run analysis
        6. Save results
        """
        analysis_run = None
        mr_branch_info = None
        
        try:
            # Load analysis run from database
            result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
            analysis_run = result.scalar_one_or_none()
            
            if not analysis_run:
                raise RuntimeError(f"Analysis run with ID {run_id} not found")
            
            logger.info(f"Starting analysis run {run_id}: {analysis_run.mode} for {analysis_run.repo_name}")

            if analysis_run.mode.value == "mr_review":
                if not analysis_run.mr_iid:
                    raise ValueError("MR IID is required for mr_review mode")

                mr_branch_info = await self.git_service.get_merge_request_branches(
                    repo_name=analysis_run.repo_name,
                    mr_iid=analysis_run.mr_iid,
                    project_id=analysis_run.project_id,
                )
                analysis_run.branch = mr_branch_info.source_branch
            
            # Update status to running
            analysis_run.status = RunStatus.running
            resolved_local_path = self._resolve_local_path(analysis_run)
            if analysis_run.local_path != resolved_local_path:
                analysis_run.local_path = resolved_local_path
            await db.commit()
            
            if analysis_run.mode.value == "architecture":
                llm_response = await self.claude_service.analyze_repository_architecture(
                    run_id=analysis_run.id,
                    local_path=analysis_run.local_path,
                    repo_name=analysis_run.repo_name,
                    branch=analysis_run.branch,
                    model=analysis_run.model,
                    prompt_version=analysis_run.prompt_version,
                )
            else:
                # MR review still relies on the API flow and local git checkout.
                await self.git_service.ensure_repo(
                    local_path=analysis_run.local_path,
                    repo_name=analysis_run.repo_name,
                    branch=analysis_run.branch
                )

                # Collect context based on analysis mode
                context = await self._collect_context(
                    analysis_run,
                    mr_branch_info=mr_branch_info,
                )
                
                # Run Claude analysis
                llm_response = await self.claude_service.analyze(
                    mode=analysis_run.mode.value,
                    context=context,
                    model=analysis_run.model,
                    prompt_version=analysis_run.prompt_version
                )
            
            # Save successful results
            analysis_run.llm_response = llm_response
            analysis_run.status = RunStatus.done
            analysis_run.finished_at = datetime.utcnow()
            analysis_run.error_log = None  # Clear any previous errors
            
            await db.commit()
            
            logger.info(f"Analysis run {run_id} completed successfully")
            
        except Exception as e:
            error_msg = f"Analysis failed: {str(e)}"
            logger.error(f"Analysis run {run_id} failed: {error_msg}", exc_info=True)
            
            # Save error state
            if analysis_run:
                analysis_run.status = RunStatus.failed
                analysis_run.error_log = error_msg
                analysis_run.finished_at = datetime.utcnow()
                
                try:
                    await db.commit()
                except Exception as commit_error:
                    logger.error(f"Failed to save error state for run {run_id}: {commit_error}")
            
            # Background tasks should persist failure state without bubbling the exception
            return

    def _resolve_local_path(self, analysis_run: AnalysisRun) -> str:
        manual_local_path = (analysis_run.local_path or "").strip()

        if analysis_run.mode.value == "architecture":
            return self.git_service.build_managed_repo_path(
                repo_name=analysis_run.repo_name,
                branch=analysis_run.branch,
                mode="architecture",
            )

        if manual_local_path:
            return manual_local_path

        return self.git_service.build_managed_repo_path(
            repo_name=analysis_run.repo_name,
            branch=analysis_run.branch,
            mode="mr-review",
        )

    async def _collect_context(self, analysis_run: AnalysisRun, mr_branch_info=None) -> str:
        """
        Collect context for analysis based on the mode.
        
        Args:
            analysis_run: The analysis run configuration
            
        Returns:
            Context string for Claude analysis
        """
        if analysis_run.mode.value == "architecture":
            return await self._collect_architecture_context(analysis_run)
        elif analysis_run.mode.value == "mr_review":
            return await self._collect_mr_review_context(
                analysis_run,
                mr_branch_info=mr_branch_info,
            )
        else:
            raise ValueError(f"Unsupported analysis mode: {analysis_run.mode}")

    async def _collect_architecture_context(self, analysis_run: AnalysisRun) -> str:
        """Collect context for architecture analysis."""
        logger.info(f"Collecting architecture context for {analysis_run.repo_name}")
        
        # Get file tree
        file_tree = await self.git_service.get_file_tree(
            local_path=analysis_run.local_path,
            max_files=200
        )
        
        # Get key files content
        key_files_content = await self.git_service.get_key_files_content(
            local_path=analysis_run.local_path
        )
        
        # Combine context
        context_parts = [
            "# Архитектурный анализ проекта",
            f"**Репозиторий**: {analysis_run.repo_name}",
            f"**Ветка**: {analysis_run.branch}",
            "",
            "## Структура файлов проекта",
            "```",
            file_tree,
            "```",
            "",
            "## Содержимое ключевых файлов",
            key_files_content
        ]
        
        return "\n".join(context_parts)

    async def _collect_mr_review_context(self, analysis_run: AnalysisRun, mr_branch_info=None) -> str:
        """Collect context for MR review analysis."""
        logger.info(f"Collecting MR review context for {analysis_run.repo_name}")
        
        if not analysis_run.mr_iid:
            raise ValueError("MR IID is required for mr_review mode")
        
        if mr_branch_info is None:
            mr_branch_info = await self.git_service.get_merge_request_branches(
                repo_name=analysis_run.repo_name,
                mr_iid=analysis_run.mr_iid,
                project_id=analysis_run.project_id,
            )

        base_branch = mr_branch_info.target_branch
        source_branch = mr_branch_info.source_branch
        
        diff_content = await self.git_service.get_mr_diff(
            local_path=analysis_run.local_path,
            branch=source_branch,
            base_branch=base_branch
        )
        
        # Combine context
        context_parts = [
            "# Code Review: Merge Request Analysis",
            f"**Репозиторий**: {analysis_run.repo_name}",
            f"**MR**: {analysis_run.mr_iid}",
            f"**Ветка**: {analysis_run.branch} → {base_branch}",
            "",
            "## Git Diff",
            "```diff",
            diff_content,
            "```"
        ]
        
        return "\n".join(context_parts)
