from copy import deepcopy
from typing import Any, Dict, List

ADDON_BUNDLES: Dict[str, Dict[str, str]] = {
    "bundle:quality": {
        "description": "Pre-vetted Ruff, ESLint, Biome, and Prettier configurations",
        "packages": "ruff prettier",
        "version": "1.0.0",
        "min_core_version": "0.40.0",
        "skills": "qa-gate code-quality",
    },
    "bundle:security": {
        "description": "Gitleaks pre-commit hooks, Semgrep SAST scans, and Trivy audits",
        "packages": "gitleaks semgrep",
        "version": "1.0.0",
        "min_core_version": "0.40.0",
        "skills": "security-audit dependency-audit",
    },
    "bundle:observability": {
        "description": "Graphify AST knowledge graph and Mermaid rendering tools",
        "packages": "graphify mermaid-cli",
        "version": "1.0.0",
        "min_core_version": "0.40.0",
        "skills": "graphify-symbol-navigator graphify-pr-impact",
    },
}


def list_available_addons() -> List[str]:
    return sorted(list(ADDON_BUNDLES.keys()))


def get_addon_manifest(bundle_name: str) -> Dict[str, Any]:
    """Return the public, versioned manifest for an add-on bundle."""
    if bundle_name not in ADDON_BUNDLES:
        raise ValueError(f"Unknown add-on bundle '{bundle_name}'. Available: {', '.join(list_available_addons())}")
    manifest = deepcopy(ADDON_BUNDLES[bundle_name])
    manifest["name"] = bundle_name
    manifest["skills"] = manifest["skills"].split()
    return manifest


def _version_tuple(version: str) -> tuple[int, ...]:
    parts = str(version).lstrip("v").split(".")
    try:
        return tuple(int(part.split("-", 1)[0]) for part in parts)
    except ValueError:
        return (0,)


def is_addon_compatible(bundle_name: str, core_version: str) -> bool:
    """Check the add-on's declared minimum core version."""
    manifest = get_addon_manifest(bundle_name)
    return _version_tuple(core_version) >= _version_tuple(manifest["min_core_version"])


def install_addon_bundle(bundle_name: str) -> bool:
    if bundle_name not in ADDON_BUNDLES:
        raise ValueError(f"Unknown add-on bundle '{bundle_name}'. Available: {', '.join(list_available_addons())}")
    return True
