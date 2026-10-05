from pydantic_settings import BaseSettings, SettingsConfigDict


class CloudSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CLOUD_", extra="ignore")

    public_url: str  # https://connector.example.com, must be reachable by Bitrix24
    bitrix_client_id: str
    bitrix_client_secret: str
    secret_key: str  # signs per-portal event handler URLs
    database_path: str = "connector.db"
    line_number: str = "PBX"  # name of the external line shown in Bitrix24
    host: str = "0.0.0.0"
    port: int = 8000
