import enum
from datetime import datetime
from sqlalchemy import String, Text, Enum, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from database import Base


class AnalysisMode(str, enum.Enum):
    architecture = "architecture"
    mr_review = "mr_review"


class RunStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[RunStatus] = mapped_column(Enum(RunStatus), default=RunStatus.pending)
    mode: Mapped[AnalysisMode] = mapped_column(Enum(AnalysisMode))

    # Repository info
    repo_name: Mapped[str] = mapped_column(String(255))
    local_path: Mapped[str] = mapped_column(String(500))
    branch: Mapped[str] = mapped_column(String(255), default="main")
    project_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mr_iid: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Analysis settings
    prompt_version: Mapped[str] = mapped_column(String(50), default="v1")
    model: Mapped[str] = mapped_column(String(100), default="claude-sonnet-4-5")
    assignee: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Results
    llm_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_log: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)