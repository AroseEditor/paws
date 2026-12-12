from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _editable() -> bool:
    """whether the running paws was installed editable (a developer checkout). an update should keep it that
    way instead of quietly replacing it with a copy that stops following the checkout."""
    import json
    from importlib import metadata

    try:
        raw = metadata.distribution("paws").read_text("direct_url.json")
        return bool(json.loads(raw or "{}").get("dir_info", {}).get("editable"))
    except (metadata.PackageNotFoundError, ValueError, OSError):
        return False


def reinstall(checkout: Path) -> tuple[bool, str]:
    base = [sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--disable-pip-version-check"]
    target = ["-e", str(checkout)] if _editable() else [str(checkout)]
    last = ""
    for extra in (["--no-build-isolation"], []):
        try:
            r = subprocess.run([*base, *extra, *target], capture_output=True, text=True, timeout=240)
        except (OSError, subprocess.SubprocessError) as error:
            return False, str(error)
        if r.returncode == 0:
            _keep_minimal()
            return True, ""
        last = (r.stderr.strip().splitlines() or ["pip failed"])[-1]
    return False, last


def _keep_minimal():
    from .. import riced, settings

    if settings.get_setting("type") == "minimal":
        riced.prune()
