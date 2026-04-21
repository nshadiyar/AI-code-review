import enum
from datetime import datetime
from sqlalchemy import String, Text, Enum, DateTime, ForeignKey, func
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


class AnalysisFinding(Base):
    __tablename__ = "analysis_findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    stable_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    code_line_key: Mapped[str | None] = mapped_column(String(500), nullable=True, index=True)
    issue_type: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True, index=True)
    line_start: Mapped[int | None] = mapped_column(nullable=True)
    line_end: Mapped[int | None] = mapped_column(nullable=True)
    status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    title: Mapped[str] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(String(50), default="unknown")
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_repeat: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
