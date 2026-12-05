import os

from backend.main import _load_environment


def test_environment_file_loads_values_without_overriding_shell_values(
    tmp_path, monkeypatch
):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "VOICEGUARD_OPENAI_MODEL=model-from-file\n"
        "VOICEGUARD_EVALUATOR=openai\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("VOICEGUARD_OPENAI_MODEL", raising=False)
    monkeypatch.setenv("VOICEGUARD_EVALUATOR", "rules")

    _load_environment(env_file)

    assert os.environ["VOICEGUARD_OPENAI_MODEL"] == "model-from-file"
    assert os.environ["VOICEGUARD_EVALUATOR"] == "rules"
