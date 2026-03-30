from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Database
    database_url: str
    
    # Anthropic
    anthropic_api_key: str
    
    # GitLab
    gitlab_token: str
    gitlab_url: str = "https://gitlab.com"
    
    # Repositories
    repos_base_path: str = "/repos"
    
    class Config:
        env_file = ".env"


settings = Settings()