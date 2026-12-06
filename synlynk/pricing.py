"""Per-model pricing in USD per million tokens."""
import json
import sys
from pathlib import Path
from typing import Optional

CACHE_WRITE_INPUT_MULTIPLIER = 1.25
EXPECTED_UNIT = "usd_per_mtok"
_TRACKED = Path(__file__).with_name("model_rates.json")


def _repo_root_path() -> Path:
    cwd = Path.cwd()
    for root in (cwd, *cwd.parents):
        git = root / ".git"
        if git.is_dir():
            return root
        if git.is_file():
            try:
                marker = git.read_text().strip()
                if marker.startswith("gitdir:"):
                    gitdir = (root / marker.partition(":")[2].strip()).resolve()
                    common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
                    return common.parent
            except OSError:
                pass
            return root
    return cwd


def _override_path() -> Path:
    return _repo_root_path() / ".synlynk" / "model_rates.json"


def _read(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def load_rate_table() -> dict:
    table = _read(_TRACKED)
    if not table or table.get("unit") != EXPECTED_UNIT:
        raise RuntimeError(f"tracked rate table {_TRACKED} missing or not {EXPECTED_UNIT}")
    models = dict(table["models"])
    path = _override_path()
    if path.exists():
        override = _read(path)
        if override and override.get("unit") == EXPECTED_UNIT:
            models.update(override.get("models", {}))
        else:
            print(f"WARNING: {path} ignored: unit must be {EXPECTED_UNIT}", file=sys.stderr)
    return {**table, "models": models}


def price_usd(model, input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens) -> Optional[float]:
    rate = load_rate_table()["models"].get(model)
    if not rate:
        return None
    cache_write = rate.get("cache_write", rate["input"] * CACHE_WRITE_INPUT_MULTIPLIER)
    return (input_tokens * rate["input"] + output_tokens * rate["output"]
            + cache_read_tokens * rate.get("cache_read", 0.0)
            + cache_creation_tokens * cache_write) / 1_000_000
