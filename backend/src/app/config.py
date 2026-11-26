from collections.abc import Callable
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    database_url: str = Field()
    enbiroment: str = Field()
    # api_docs_enabled: str = Field
    model_config = SettingsConfigDict(env_file=".env", extra="forbid")
