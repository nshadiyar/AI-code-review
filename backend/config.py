from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Database
    database_url: str
    
    # Anthropic
    anthropic_api_key: str = ""
    
    # GitLab
    gitlab_token: str
    gitlab_url: str = "https://gitlab.com"
    
    # Repositories
    repos_base_path: str = "../analysis_repos"
    analysis_runtime_path: str = "../analysis_runtime"

    # Claude CLI
    claude_cli_command: str = "claude"
    claude_cli_extra_args: str = ""
    claude_cli_timeout_seconds: int = 1800

    @property
    def backend_dir(self) -> Path:
        return Path(__file__).resolve().parent

    @property
    def resolved_repos_base_path(self) -> Path:
        repos_base_path = Path(self.repos_base_path)
        if not repos_base_path.is_absolute():
            repos_base_path = (self.backend_dir / repos_base_path).resolve()
        return repos_base_path

    @property
    def resolved_analysis_runtime_path(self) -> Path:
        runtime_path = Path(self.analysis_runtime_path)
        if not runtime_path.is_absolute():
            runtime_path = (self.backend_dir / runtime_path).resolve()
        return runtime_path

    @property
    def scripts_dir(self) -> Path:
        return self.backend_dir / "scripts"
    
    class Config:
        env_file = "../.env"


settings = Settings()