"""The production stack as distributed: scripts/init-env.sh and docker-compose.prod.yml."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SECRETS = (
    "POSTGRES_PASSWORD",
    "MINIO_ROOT_PASSWORD",
    "JWT_SECRET",
    "RAGNEX_ENCRYPTION_KEY",
    "OPENSEARCH_INITIAL_ADMIN_PASSWORD",
)


def _bash() -> str:
    bash = shutil.which("bash")
    if bash is None or shutil.which("openssl") is None:
        pytest.skip("needs bash and openssl")
    return bash


def _init_env(out: Path) -> subprocess.CompletedProcess[str]:
    # The path as bash sees it: forward slashes work for Git Bash on Windows too.
    return subprocess.run(
        [_bash(), str(ROOT / "scripts" / "init-env.sh"), out.as_posix()],
        capture_output=True,
        text=True,
    )


def _read_env(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


@pytest.fixture
def env_file(tmp_path) -> Path:
    out = tmp_path / ".env.prod"
    result = _init_env(out)
    assert result.returncode == 0, result.stderr
    return out


def test_init_env_generates_every_required_secret(env_file):
    values = _read_env(env_file)
    assert all(values[name] for name in SECRETS), values
    assert len(set(values[name] for name in SECRETS)) == len(SECRETS)
    # The forms the stack needs (docs/deployment.md#generating-them).
    assert len(base64.b64decode(values["RAGNEX_ENCRYPTION_KEY"], validate=True)) == 32
    assert len(bytes.fromhex(values["JWT_SECRET"])) == 32
    bytes.fromhex(values["POSTGRES_PASSWORD"])  # goes into a URL: no @ : / #
    password = values["OPENSEARCH_INITIAL_ADMIN_PASSWORD"]
    assert any(c.isupper() for c in password) and any(c.islower() for c in password)
    assert any(c.isdigit() for c in password) and any(not c.isalnum() for c in password)
    # The rest of the example is kept as it is.
    example = _read_env(ROOT / ".env.prod.example")
    assert {k: v for k, v in values.items() if k not in SECRETS} == {
        k: v for k, v in example.items() if k not in SECRETS
    }


def test_init_env_never_overwrites(env_file):
    before = env_file.read_text(encoding="utf-8")
    result = _init_env(env_file)
    assert result.returncode != 0
    assert "already exists" in result.stderr
    assert env_file.read_text(encoding="utf-8") == before


def _compose_config(env_file: Path) -> dict:
    if shutil.which("docker") is None:
        pytest.skip("needs docker")
    result = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "docker-compose.prod.yml"),
         "--env-file", str(env_file), "config", "--format", "json"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 and "is not a docker command" in result.stderr:
        pytest.skip("needs docker compose")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_example_settings_run_the_models_in_the_stack(env_file):
    """With only Docker and the generated .env.prod, Ollama runs in the stack and the
    API and worker start after their models are pulled."""
    config = _compose_config(env_file)
    services = config["services"]
    assert {"ollama", "ollama-pull"} <= services.keys()
    for name in ("api", "worker"):
        assert services[name]["environment"]["OLLAMA_BASE_URL"] == "http://ollama:11434"
        assert services[name]["depends_on"]["ollama-pull"]["condition"] == (
            "service_completed_successfully"
        )


def test_stack_starts_without_the_ollama_profile(env_file, tmp_path):
    """Models elsewhere (Ollama on the host, OpenAI, ...): the API and worker don't wait
    for the bundled Ollama, which isn't started."""
    text = env_file.read_text(encoding="utf-8").replace("COMPOSE_PROFILES=ollama\n", "")
    no_profile = tmp_path / "no-profile.env"
    no_profile.write_text(text, encoding="utf-8")
    services = _compose_config(no_profile)["services"]
    assert "ollama" not in services and "ollama-pull" not in services
    assert {"api", "worker", "frontend"} <= services.keys()
