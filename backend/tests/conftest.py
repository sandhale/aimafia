"""Keep tests hermetic: never read a developer's .env, real LLM key or real database."""
import os

os.environ["MAFIA_SKIP_DOTENV"] = "1"
for _name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "DATABASE_URL"):
    os.environ.pop(_name, None)
