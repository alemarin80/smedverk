"""Which products (repos with a smedverk.toml) this machine has, wherever they live.

The factory records a product's path the first time it is used there (`smedverk init`, or any command run inside it), in
~/.config/smedverk/products.json. Folders next to the factory that have a smedverk.toml are included too, so an existing layout
works before anything is registered. Entries whose folder or smedverk.toml is gone are skipped."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import FILE


def registry_file() -> Path:
    return Path(os.environ.get("SMEDVERK_PRODUCTS_FILE") or Path.home() / ".config" / "smedverk" / "products.json")


def _stored() -> list[str]:
    try:
        data = json.loads(registry_file().read_text())
    except (OSError, ValueError):
        return []
    return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []


def register(product: Path) -> None:
    """Remember `product` (no-op if it has no smedverk.toml or is already known). Never raises: bookkeeping must not stop a run."""
    try:
        product = product.resolve()
        if not (product / FILE).exists() or str(product) in _stored():
            return
        f = registry_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(_stored() + [str(product)], indent=1) + "\n")
    except OSError:
        pass


def listing(factory_root: Path) -> list[Path]:
    """Registered products, then folders next to the factory that look like products; no duplicates, only ones that still exist."""
    found: list[Path] = []
    candidates = [Path(p) for p in _stored()]
    if factory_root.parent.is_dir():
        candidates += sorted(factory_root.parent.iterdir())
    for p in candidates:
        if (p / FILE).exists() and p.resolve() not in found:
            found.append(p.resolve())
    return found
