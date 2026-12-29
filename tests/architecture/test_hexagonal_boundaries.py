from __future__ import annotations

import ast
import sys
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "podman_mcp"
DOMAIN_ROOT = SRC_ROOT / "domain"
INFRA_ROOT = SRC_ROOT / "infrastructure"


def _iter_python_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if p.is_file())


def _extract_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imports.append(node.module)
    return imports


class TestHexagonalArchitectureBoundaries:
    def test_domain_imports_only_stdlib_and_domain_modules(self) -> None:
        stdlib_names = sys.stdlib_module_names
        violations: list[str] = []

        for py_file in _iter_python_files(DOMAIN_ROOT):
            for module in _extract_imports(py_file):
                top = module.split(".", 1)[0]
                if module == "podman_mcp.domain" or module.startswith("podman_mcp.domain."):
                    continue
                if top in stdlib_names:
                    continue
                violations.append(f"{py_file.relative_to(SRC_ROOT)} imports forbidden '{module}'")

        assert violations == [], "Domain hexagonal boundary violations:\n" + "\n".join(violations)

    def test_infrastructure_never_imports_application(self) -> None:
        violations: list[str] = []
        for py_file in _iter_python_files(INFRA_ROOT):
            for module in _extract_imports(py_file):
                if module == "podman_mcp.application" or module.startswith(
                    "podman_mcp.application."
                ):
                    violations.append(
                        f"{py_file.relative_to(SRC_ROOT)} imports forbidden '{module}'"
                    )

        assert violations == [], "Infrastructure hexagonal boundary violations:\n" + "\n".join(
            violations
        )

    def test_zero_subprocess_os_system_or_shell_true_across_src(self) -> None:
        violations: list[str] = []
        for py_file in _iter_python_files(SRC_ROOT):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            rel = py_file.relative_to(SRC_ROOT)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "subprocess" or alias.name.startswith("subprocess."):
                            violations.append(f"{rel}: imports subprocess")
                elif isinstance(node, ast.ImportFrom):
                    if node.module and (
                        node.module == "subprocess" or node.module.startswith("subprocess.")
                    ):
                        violations.append(f"{rel}: imports from subprocess")
                elif isinstance(node, ast.Call):
                    if (
                        isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "os"
                        and node.func.attr in {"system", "popen"}
                    ):
                        violations.append(f"{rel}: calls os.{node.func.attr}")
                    for kw in node.keywords:
                        if (
                            kw.arg == "shell"
                            and isinstance(kw.value, ast.Constant)
                            and kw.value.value is True
                        ):
                            violations.append(f"{rel}: passes shell=True")

        assert violations == [], "Safe execution violations:\n" + "\n".join(violations)
