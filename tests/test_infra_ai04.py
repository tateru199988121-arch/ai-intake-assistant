"""AI-04 驗收測試：CI workflow、runtime/dev 依賴分離、ruff/mypy 設定與非 root Dockerfile。"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_ai04_ci_workflow_runs_pytest_ruff_mypy_cov_and_node():
    """AI-04：須提供 .github/workflows/ci.yml，配置 Python 3.12 與 Node.js 並執行 pytest-cov、ruff、mypy 與 JS 語法檢查。"""
    ci_path = ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.is_file(), "缺少 .github/workflows/ci.yml"
    text = ci_path.read_text(encoding="utf-8")

    assert "3.12" in text
    assert "setup-node" in text
    assert "requirements-dev.txt" in text
    assert "ruff" in text
    assert "mypy" in text
    assert "--cov" in text
    assert "node --check" in text


def test_ai04_requirements_split_runtime_and_dev():
    """AI-04：requirements.txt 僅留執行期依賴（不可混入 pytest），開發／測試套件拆至 requirements-dev.txt。"""
    runtime_path = ROOT / "requirements.txt"
    dev_path = ROOT / "requirements-dev.txt"
    assert runtime_path.is_file()
    assert dev_path.is_file(), "缺少 requirements-dev.txt"

    runtime_lines = [
        line.strip().lower()
        for line in runtime_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(line.startswith("python-dotenv") for line in runtime_lines)
    assert not any(line.startswith(("pytest", "ruff", "mypy")) for line in runtime_lines)

    dev_text = dev_path.read_text(encoding="utf-8").lower()
    assert "-r requirements.txt" in dev_text
    for pkg in ("pytest", "pytest-cov", "ruff", "mypy"):
        assert pkg in dev_text, f"requirements-dev.txt 缺少 {pkg}"


def test_ai04_pyproject_configures_ruff_and_mypy():
    """AI-04：pyproject.toml 須集中定義 ruff 與 mypy 設定。"""
    pyproject = ROOT / "pyproject.toml"
    assert pyproject.is_file(), "缺少 pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    assert "[tool.ruff]" in text
    assert "[tool.mypy]" in text


def test_ai04_dockerfile_uses_non_root_user_healthcheck_and_dockerignore():
    """AI-04：Dockerfile 須使用非 root 使用者、設定 /health HEALTHCHECK 並附 .dockerignore 排除機密與非必要檔。"""
    dockerfile = ROOT / "Dockerfile"
    dockerignore = ROOT / ".dockerignore"
    assert dockerfile.is_file(), "缺少 Dockerfile"
    assert dockerignore.is_file(), "缺少 .dockerignore"

    df_text = dockerfile.read_text(encoding="utf-8")
    assert "requirements.txt" in df_text
    assert "--no-cache-dir" in df_text
    assert "HEALTHCHECK" in df_text and "/health" in df_text
    user_matches = re.findall(r"^USER\s+(\S+)", df_text, flags=re.MULTILINE)
    assert user_matches, "Dockerfile 缺少非 root USER 指令"
    assert user_matches[-1].lower() not in {"root", "0"}

    di_lines = {
        line.strip()
        for line in dockerignore.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    for must_ignore in (".env", ".git", ".venv", "__pycache__"):
        assert any(must_ignore in item for item in di_lines), f".dockerignore 缺少 {must_ignore}"
