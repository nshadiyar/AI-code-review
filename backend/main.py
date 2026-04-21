import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from database import engine
from models import Base
from routers import runs, api

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


FINDINGS_TABLE_PATCHES = [
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS stable_key VARCHAR(255)",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS code_line_key VARCHAR(500)",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS issue_type VARCHAR(100)",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS category VARCHAR(100)",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS file_path VARCHAR(500)",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS line_start INTEGER",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS line_end INTEGER",
    "ALTER TABLE analysis_findings ADD COLUMN IF NOT EXISTS status VARCHAR(50)",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    logger.info("Starting AI Code Reviewer application...")
    
    # Create database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for statement in FINDINGS_TABLE_PATCHES:
            await conn.exec_driver_sql(statement)

    logger.info("Database tables created successfully")
    logger.info("Application startup complete")
    
    yield
    
    # Shutdown
    logger.info("Shutting down AI Code Reviewer application...")


# Create FastAPI application
app = FastAPI(
    title="AI Code Reviewer",
    description="Full-stack приложение для AI code review и архитектурного анализа GitLab-репозиториев",
    version="1.0.0",
    lifespan=lifespan
)

# Include routers
app.include_router(runs.router)
app.include_router(api.router)

# Health check endpoint at root level
@app.get("/health")
async def health_check():
    """Simple health check endpoint."""
    return {"status": "ok", "service": "AI Code Reviewer"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
