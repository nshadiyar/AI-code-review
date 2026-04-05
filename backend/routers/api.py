import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from database import get_db
from models import AnalysisRun, RunStatus
from schemas import AnalysisRunResponse, AnalysisRunCreate, HealthResponse
from services.analyzer import Analyzer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")
analyzer = Analyzer()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(status="ok")


@router.get("/runs", response_model=List[AnalysisRunResponse])
async def get_runs(db: AsyncSession = Depends(get_db)):
    """Get list of all analysis runs."""
    try:
        result = await db.execute(
            select(AnalysisRun).order_by(desc(AnalysisRun.created_at))
        )
        runs = result.scalars().all()
        return [AnalysisRunResponse.from_orm(run) for run in runs]
    except Exception as e:
        logger.error(f"Failed to get runs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/runs/{run_id}", response_model=AnalysisRunResponse)
async def get_run(run_id: int, db: AsyncSession = Depends(get_db)):
    """Get specific analysis run by ID."""
    try:
        result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
        run = result.scalar_one_or_none()
        
        if not run:
            raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
        
        return AnalysisRunResponse.from_orm(run)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get run {run_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/runs", response_model=AnalysisRunResponse)
async def create_run(
    run_data: AnalysisRunCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Create new analysis run."""
    try:
        # Create new analysis run
        analysis_run = AnalysisRun(
            mode=run_data.mode,
            repo_name=run_data.repo_name,
            local_path=(run_data.local_path or "").strip(),
            branch=run_data.branch,
            project_id=run_data.project_id,
            mr_iid=run_data.mr_iid,
            prompt_version=run_data.prompt_version,
            model=run_data.model,
            assignee=run_data.assignee,
            status=RunStatus.pending
        )
        
        db.add(analysis_run)
        await db.commit()
        await db.refresh(analysis_run)
        
        # Start analysis in background
        background_tasks.add_task(analyzer.run, analysis_run.id, db)
        
        logger.info(f"Created analysis run {analysis_run.id} via API")
        
        return AnalysisRunResponse.from_orm(analysis_run)
        
    except Exception as e:
        logger.error(f"Failed to create analysis run via API: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/runs/{run_id}/rerun", response_model=AnalysisRunResponse)
async def rerun_analysis(
    run_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Rerun existing analysis with same parameters."""
    try:
        # Get the original run
        result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
        original_run = result.scalar_one_or_none()
        
        if not original_run:
            raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
        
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
        
        logger.info(f"Created rerun {new_run.id} from original run {run_id} via API")
        
        return AnalysisRunResponse.from_orm(new_run)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to rerun analysis {run_id} via API: {e}")
        raise HTTPException(status_code=500, detail=str(e))
