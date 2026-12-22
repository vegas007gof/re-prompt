from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    demo_mode: bool = False
    daily_limit: int = 5
    db_path: str = "data/bot.sqlite3"
    admin_ids: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def admins(self) -> set[int]:
        result: set[int] = set()
        for raw in self.admin_ids.split(","):
            value = raw.strip()
            if value.isdigit():
                result.add(int(value))
        return result

    @property
    def use_demo(self) -> bool:
        return self.demo_mode or not self.gemini_api_key.strip()
