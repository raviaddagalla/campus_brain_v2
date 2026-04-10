from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Telegram
    telegram_api_id: int = 0
    telegram_api_hash: str = ""
    telegram_string_session: str = ""
    telegram_storage_channel: int = 0

    # MongoDB
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "campus_brain"

    # Gemini AI
    gemini_api_key: str = ""

    # App
    secret_key: str = "change-me-to-a-random-64-char-string"
    allowed_origins: str = "*"
    max_file_size_mb: int = 2048

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",")]


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
