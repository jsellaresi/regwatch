import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "regwatch"
CAPABILITIES = {"ingestion", "document_intake", "guardrails", "retrieval", "analysis", "review",
                "reporting", "memory", "caching"}
COMPOSERS = {"pipeline", "api"}
FOUNDATION = {"shared", "platform"}
# Capability-to-capability dependencies accepted by ADR-0015 (through the public API).
ALLOWED = {("reporting", "memory"), ("ingestion", "caching")}


def _imports(package: str) -> set[tuple[str, str]]:
    found = set()
    for path in (PACKAGE / package).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [f"regwatch.{a.name}" for a in node.names] if node.module == "regwatch" else [node.module]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            for name in names:
                parts = name.split(".")
                if parts[0] == "regwatch" and len(parts) > 1:
                    found.add((parts[1], name))
    return found


def _present(names: set[str]) -> list[str]:
    return sorted(n for n in names if (PACKAGE / n).is_dir())


def test_foundation_packages_import_no_capability_or_composer():
    for package in _present(FOUNDATION):
        bad = {name for top, name in _imports(package) if top in CAPABILITIES | COMPOSERS}
        assert not bad, f"{package} must not import {sorted(bad)}"


def test_capabilities_do_not_import_the_composers():
    for package in _present(CAPABILITIES):
        bad = {name for top, name in _imports(package) if top in COMPOSERS}
        assert not bad, f"{package} must not import {sorted(bad)}"


def test_capabilities_depend_on_each_other_only_through_the_public_api():
    for package in _present(CAPABILITIES):
        for top, name in _imports(package):
            if top in CAPABILITIES and top != package:
                assert (package, top) in ALLOWED, f"{package} -> {top} is not allowed by ADR-0015"
                assert name.count(".") == 1, f"{package} must import {top} through its package, not {name}"


def test_capability_dependencies_have_no_cycles():
    for a, b in ALLOWED:
        assert (b, a) not in ALLOWED
