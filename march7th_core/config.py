from pydantic import BaseModel, Field, field_validator


class Config(BaseModel):
    march7th_llm_api_key: str = ""
    march7th_llm_base_url: str = "https://api.deepseek.com/v1"
    march7th_llm_model: str = "deepseek-chat"
    march7th_max_history_turns: int = Field(default=8, ge=0, le=50)
    march7th_cooldown_seconds: float = Field(default=1.5, ge=0, le=60)
    march7th_max_reply_chars: int = Field(default=160, ge=40, le=2000)
    march7th_enable_group: bool = True
    march7th_enable_private: bool = True
    march7th_temperature: float = Field(default=0.95, ge=0, le=2)
    march7th_max_input_chars: int = Field(default=500, ge=20, le=4000)
    march7th_enable_corpus: bool = True
    march7th_system_extra: str = ""

    @field_validator("march7th_llm_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")
