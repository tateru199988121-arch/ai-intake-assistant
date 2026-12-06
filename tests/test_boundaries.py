"""以 AST 檢查分層，無須執行尚未實作的介面。"""

import ast
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
NETWORK_MODULES = {
    "socket",
    "_socket",
    "socketserver",
    "ssl",
    "_ssl",
    "urllib",
    "http",
    "ftplib",
    "smtplib",
    "imaplib",
    "poplib",
    "telnetlib",
    "nntplib",
    "xmlrpc",
    "asyncore",
    "asynchat",
    "wsgiref",
}


def imported_modules(package):
    for path in sorted((ROOT / package).rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = path.relative_to(ROOT)
        package_parts = list(relative.parts[:-1])
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package_parts[: len(package_parts) - node.level + 1]
                    if node.module:
                        names = [".".join(base + node.module.split("."))]
                    else:
                        names = [".".join(base + alias.name.split(".")) for alias in node.names]
                else:
                    names = [node.module or ""]
            for name in names:
                yield str(relative), node.lineno, name


def test_core_imports_only_standard_library_and_core():
    """任務單boundaries：core每個import的頂層名稱必須屬標準庫或core，第三方依賴數應為0。"""
    allowed = sys.stdlib_module_names | {"core"}
    violations = [
        f"{path}:{line}: {module}"
        for path, line, module in imported_modules("core")
        if module.split(".")[0] not in allowed
    ]
    assert violations == [], "core 出現非允許依賴：\n" + "\n".join(violations)


def test_core_never_imports_network_modules_agent_or_web():
    """任務單boundaries：即使是標準庫，core也禁用網路模組，並禁止依賴agent/web，違規數應0。"""
    forbidden = NETWORK_MODULES | {"agent", "web"}
    violations = [
        f"{path}:{line}: {module}"
        for path, line, module in imported_modules("core")
        if module.split(".")[0] in forbidden
    ]
    assert violations == [], "core 出現網路或反向依賴：\n" + "\n".join(violations)


def test_agent_never_imports_web():
    """任務單boundaries：agent可依賴core但不能反向依賴web，所有agent來源的web匯入數應0。"""
    violations = [
        f"{path}:{line}: {module}"
        for path, line, module in imported_modules("agent")
        if module.split(".")[0] == "web"
    ]
    assert violations == [], "agent 出現 web 反向依賴：\n" + "\n".join(violations)
