from datetime import datetime
from typing import Optional
from pydantic import BaseModel
from models import AnalysisMode, RunStatus


class AnalysisRunCreate(BaseModel):
    mode: AnalysisMode
    repo_name: str
    local_path: Optional[str] = None
    branch: str = "main"
    project_id: Optional[str] = None
    mr_iid: Optional[str] = None
    prompt_version: str = "v1"
    model: str = "claude-sonnet-4-5"
    assignee: Optional[str] = None


class AnalysisRunResponse(BaseModel):
    id: int
    status: RunStatus
    mode: AnalysisMode
    repo_name: str
    local_path: str
    branch: str
    project_id: Optional[str]
    mr_iid: Optional[str]
    prompt_version: str
    model: str
    assignee: Optional[str]
    llm_response: Optional[str]
    error_log: Optional[str]
    created_at: datetime
    finished_at: Optional[datetime]

    class Config:
        from_attributes = True


class HealthResponse(BaseModel):
    status: str
