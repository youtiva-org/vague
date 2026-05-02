import json
from typing import List, Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Runtime configuration loaded from environment / .env file."""

    APP_NAME: str = "vague-chat"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    CHAT_MODEL: str = "gpt-5.4-2026-03-05"
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    IMAGE_MODEL: str = "gpt-image-1"

    OPENAI_API_KEY: Optional[str] = None
    PERPLEXITY_API_KEY: Optional[str] = None
    BROWSER_USE_API_KEY: Optional[str] = None

    PINECONE_API_KEY: Optional[str] = None
    PINECONE_ENVIRONMENT: str = "us-east-1"
    PINECONE_INDEX_NAME: str = "real-estate"
    PINECONE_DIMENSION: int = 1536

    MAX_FILE_SIZE_MB: int = 50
    ALLOWED_FILE_EXTENSIONS: str = (
        '[".pdf", ".txt", ".docx", ".md", ".pptx", ".tex", ".ts", ".csv", ".xlsx", ".xls"]'
    )
    UPLOAD_FOLDER_PATH: str = "./uploads"

    class Config:
        env_file = ".env"
        case_sensitive = True
        extra = "ignore"

    @property
    def allowed_extensions(self) -> List[str]:
        try:
            parsed = json.loads(self.ALLOWED_FILE_EXTENSIONS)
            return [str(e).lower().strip() for e in parsed]
        except Exception:
            return [
                e.strip().lower()
                for e in self.ALLOWED_FILE_EXTENSIONS.replace("[", "")
                .replace("]", "")
                .replace('"', "")
                .replace("'", "")
                .split(",")
                if e.strip()
            ]


settings = Settings()
