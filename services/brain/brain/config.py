"""Environment-driven settings for the brain service."""
import os


def env(name, default=""):
    return os.environ.get(name, default)


class Settings:
    def __init__(self):
        self.provider = env("LLM_PROVIDER", "auto").lower()          # auto | anthropic | ollama | offline
        self.anthropic_key = env("ANTHROPIC_API_KEY")
        self.anthropic_url = env("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
        self.anthropic_model = env("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        self.ollama_url = env("OLLAMA_URL", "http://ollama:11434").rstrip("/")
        self.ollama_model = env("OLLAMA_MODEL", "qwen2.5:7b-instruct")
        self.redis_url = env("REDIS_URL")
        self.services = {
            "trip": env("TRIP_URL", "http://trip:8000"),
            "career": env("CAREER_URL", "http://career:8000"),
            "health": env("HEALTH_URL", "http://health:8000"),
            "queue": env("QUEUE_URL", "http://queue:8000"),
        }
        self.internal_token = env("INTERNAL_TOKEN")
        self.max_tool_rounds = int(env("MAX_TOOL_ROUNDS", "6"))
        self.max_history = int(env("MAX_HISTORY", "20"))
        self.session_ttl = int(env("SESSION_TTL_S", "86400"))
        self.llm_timeout = float(env("LLM_TIMEOUT_S", "90"))
