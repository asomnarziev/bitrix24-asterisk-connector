from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="AGENT_", extra="ignore")

    ami_host: str = "127.0.0.1"
    ami_port: int = 5038
    ami_user: str
    ami_secret: str

    cloud_ws_url: str  # wss://connector.example.com/agent/ws
    member_id: str  # Bitrix24 portal member_id shown in the app settings page
    token: str  # agent token shown in the app settings page

    internal_ext_regex: str = r"^\d{2,5}$"
    recordings_dir: Path | None = Path("/var/spool/asterisk/monitor")
    max_recording_bytes: int = 20 * 1024 * 1024

    # FreePBX 13+ uses PJSIP/{ext}; older FreePBX and Issabel usually SIP/{ext}
    originate_channel: str = "PJSIP/{ext}"
    originate_context: str = "from-internal"
