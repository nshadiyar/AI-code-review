import logging
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, Form, Request, BackgroundTasks
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from database import get_db
from models import AnalysisRun, AnalysisMode, RunStatus
from services.analyzer import Analyzer

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory="templates")
analyzer = Analyzer()


def _get_markdown_report_path(run: AnalysisRun) -> str | None:
    if run.mode != AnalysisMode.architecture:
        return None
    return str(Path(run.local_path) / ".ai-code-review" / f"architecture-report-run-{run.id}.md")


@router.get("/", response_class=HTMLResponse)
async def runs_list(request: Request, db: AsyncSession = Depends(get_db)):
    """Display list of all analysis runs."""
    try:
        # Get all runs ordered by creation date (newest first)
        result = await db.execute(
            select(AnalysisRun).order_by(desc(AnalysisRun.created_at))
        )
        runs = result.scalars().all()
        
        return templates.TemplateResponse(
            "runs_list.html",
            {"request": request, "runs": runs}
        )
    except Exception as e:
        logger.error(f"Failed to load runs list: {e}")
        return templates.TemplateResponse(
            "runs_list.html",
            {"request": request, "runs": [], "error": str(e)}
        )


@router.get("/runs/new", response_class=HTMLResponse)
async def run_form(request: Request):
    """Display form for creating new analysis run."""
    return templates.TemplateResponse(
        "run_form.html",
        {"request": request}
    )


@router.post("/runs")
async def create_run(
    background_tasks: BackgroundTasks,
    repo_name: str = Form(...),
    local_path: str = Form(default=""),
    branch: str = Form(default="main"),
    mode: AnalysisMode = Form(...),
    project_id: str = Form(default=None),
    mr_iid: str = Form(default=None),
    prompt_version: str = Form(default="v1"),
    model: str = Form(default="claude-sonnet-4-5"),
    assignee: str = Form(default=None),
    db: AsyncSession = Depends(get_db)
):
    """Create new analysis run and start it in background."""
    try:
        # Validate required fields for MR review
        if mode == AnalysisMode.mr_review and not mr_iid:
            # Return to form with error
            return templates.TemplateResponse(
                "run_form.html",
                {
                    "request": None,  # Will be handled in template
                    "error": "MR IID is required for MR review mode",
                    "form_data": {
                        "repo_name": repo_name,
                        "local_path": local_path,
                        "branch": branch,
                        "mode": mode,
                        "project_id": project_id,
                        "mr_iid": mr_iid,
                        "prompt_version": prompt_version,
                        "model": model,
                        "assignee": assignee,
                    }
                }
            )
        
        # Clean up optional fields
        if project_id == "":
            project_id = None
        if mr_iid == "":
            mr_iid = None
        if assignee == "":
            assignee = None
        
        # Create new analysis run
        analysis_run = AnalysisRun(
            mode=mode,
            repo_name=repo_name,
            local_path=local_path.strip(),
            branch=branch,
            project_id=project_id,
            mr_iid=mr_iid,
            prompt_version=prompt_version,
            model=model,
            assignee=assignee,
            status=RunStatus.pending
        )
        
        db.add(analysis_run)
        await db.commit()
        await db.refresh(analysis_run)
        
        # Start analysis in background
        background_tasks.add_task(analyzer.run, analysis_run.id, db)
        
        logger.info(f"Created analysis run {analysis_run.id} for {repo_name}")
        
        # Redirect to the run details page
        return RedirectResponse(
            url=f"/runs/{analysis_run.id}",
            status_code=303
        )
        
    except Exception as e:
        logger.error(f"Failed to create analysis run: {e}")
        return templates.TemplateResponse(
            "run_form.html",
            {
                "request": None,
                "error": f"Failed to create analysis run: {str(e)}",
                "form_data": {
                    "repo_name": repo_name,
                    "local_path": local_path,
                    "branch": branch,
                    "mode": mode,
                    "project_id": project_id,
                    "mr_iid": mr_iid,
                    "prompt_version": prompt_version,
                    "model": model,
                    "assignee": assignee,
                }
            }
        )


@router.get("/runs/{run_id}", response_class=HTMLResponse)
async def run_report(request: Request, run_id: int, db: AsyncSession = Depends(get_db)):
    """Display analysis run report."""
    try:
        # Get the analysis run
        result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
        run = result.scalar_one_or_none()
        
        if not run:
            return templates.TemplateResponse(
                "report.html",
                {"request": request, "error": f"Analysis run {run_id} not found"}
            )
        
        return templates.TemplateResponse(
            "report.html",
            {
                "request": request,
                "run": run,
                "markdown_report_path": _get_markdown_report_path(run),
            }
        )
        
    except Exception as e:
        logger.error(f"Failed to load run report {run_id}: {e}")
        return templates.TemplateResponse(
            "report.html",
            {"request": request, "error": str(e)}
        )


@router.post("/runs/{run_id}/rerun")
async def rerun_analysis(
    run_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Create a copy of existing run and start it again."""
    try:
        # Get the original run
        result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
        original_run = result.scalar_one_or_none()
        
        if not original_run:
            return RedirectResponse(
                url=f"/runs/{run_id}?error=Run not found",
                status_code=303
            )
        
        # Create new run with same parameters
        new_run = AnalysisRun(
            mode=original_run.mode,
            repo_name=original_run.repo_name,
            local_path=original_run.local_path,
            branch=original_run.branch,
            project_id=original_run.project_id,
            mr_iid=original_run.mr_iid,
            prompt_version=original_run.prompt_version,
            model=original_run.model,
            assignee=original_run.assignee,
            status=RunStatus.pending
        )
        
        db.add(new_run)
        await db.commit()
        await db.refresh(new_run)
        
        # Start analysis in background
        background_tasks.add_task(analyzer.run, new_run.id, db)
        
        logger.info(f"Created rerun {new_run.id} from original run {run_id}")
        
        # Redirect to the new run
        return RedirectResponse(
            url=f"/runs/{new_run.id}",
            status_code=303
        )
        
    except Exception as e:
        logger.error(f"Failed to rerun analysis {run_id}: {e}")
        return RedirectResponse(
            url=f"/runs/{run_id}?error=Failed to rerun: {str(e)}",
            status_code=303
        )
