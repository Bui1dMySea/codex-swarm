"""Opt-in OpenAI API transport. No desktop credentials or cross-provider fallback."""
import os

SOURCE = "openai_api"
MODEL = "gpt-5-mini-2025-08-07"
BASE_URL = "https://api.openai.com/v1"
_key = None


def enabled(plan):
    return plan["leads"][0]["source"] == SOURCE


def configure(value):
    global _key
    value = (value or "").strip()
    if not value or not value.isascii() or not value.isprintable() or " " in value:
        raise ValueError("需要有效的 OpenAI API Key。运行 python3.12 scripts/start.py 或设置 OPENAI_API_KEY。")
    _key = value


def key():
    if _key is None:
        configure(os.environ.pop("OPENAI_API_KEY", None))
    return _key


def preflight(plan):
    if enabled(plan):
        key()
        os.environ["OPENAI_AGENTS_DONT_LOG_MODEL_DATA"] = "1"
        os.environ["OPENAI_AGENTS_DONT_LOG_TOOL_DATA"] = "1"
        # Catch a missing SDK before creating a run or consuming any call budget.
        try:
            import sdk_worker  # noqa: F401
        except ImportError:
            raise RuntimeError("缺少 SDK 依赖，请使用 python3.12 scripts/start.py 完成安装。") from None
