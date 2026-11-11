from pydantic import BaseModel, Field, field_validator


class Config(BaseModel):
    march7th_llm_api_key: str = ""
    march7th_llm_base_url: str = "https://api.deepseek.com/v1"
    march7th_llm_model: str = "deepseek-chat"
    march7th_max_history_turns: int = Field(default=8, ge=0, le=50)
    march7th_cooldown_seconds: float = Field(default=1.5, ge=0, le=60)
    march7th_max_reply_chars: int = Field(default=40, ge=20, le=2000)
    march7th_enable_group: bool = True
    march7th_enable_private: bool = True
    march7th_temperature: float = Field(default=0.95, ge=0, le=2)
    march7th_max_input_chars: int = Field(default=500, ge=20, le=4000)
    march7th_enable_corpus: bool = True
    march7th_system_extra: str = ""

    march7th_group_silence: bool = True
    march7th_memory_enabled: bool = True
    march7th_style_retry: int = Field(default=1, ge=0, le=3)
    march7th_style_max_single_chars: int = Field(default=20, ge=8, le=120)
    march7th_style_max_chunks: int = Field(default=3, ge=1, le=5)
    march7th_chunk_delay_min: float = Field(default=0.8, ge=0, le=10)
    march7th_chunk_delay_max: float = Field(default=2.0, ge=0, le=10)
    march7th_typing_chars_per_second: float = Field(default=3.0, gt=0, le=30)
    march7th_read_delay_seconds: float = Field(default=2.0, ge=0, le=30)
    march7th_follow_window_seconds: float = Field(default=180.0, ge=0, le=3600)
    march7th_proactive_window: int = Field(default=20, ge=1, le=200)
    march7th_proactive_limit: int = Field(default=3, ge=0, le=50)
    march7th_pacing_enabled: bool = True
    march7th_close_peers: str = ""
    march7th_familiar_peers: str = ""
    march7th_known_peers: str = ""

    @field_validator("march7th_llm_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("march7th_chunk_delay_max")
    @classmethod
    def _keep_delay_order(cls, value: float, info) -> float:
        low = info.data.get("march7th_chunk_delay_min", 0.8)
        return max(value, low)
