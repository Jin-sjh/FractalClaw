"""提供方默认地址：Ollama 的 OpenAI 兼容接口在 /v1 下（I-008）。"""

from pathlib import Path

from fractalclaw.llm.provider_pool import PROVIDER_CONFIG


def test_ollama_default_base_url_points_at_the_openai_compatible_api():
    assert PROVIDER_CONFIG["ollama"]["default_base_url"] == "http://localhost:11434/v1"


def test_env_example_ollama_url_matches_the_default():
    example = Path(__file__).parent.parent / ".env.example"
    lines = [
        line.strip() for line in example.read_text(encoding="utf-8").splitlines()
        if "OLLAMA_BASE_URL" in line
    ]
    assert lines and all(line.lstrip("# ").endswith("/v1") for line in lines)
