"""Runtime loaders for bundled python-hwpx wheel, reference assets, and base templates."""

from __future__ import annotations

import base64
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
_CACHE_DIR = Path(tempfile.gettempdir()) / "hwpx_skill_cache_v1"


def ensure_python_hwpx() -> Path:
    """Unpack bundled python-hwpx wheel once into temp cache and add to sys.path."""
    pkg_dir = _CACHE_DIR / "python_hwpx"
    marker = pkg_dir / "hwpx" / "__init__.py"
    if not marker.is_file():
        b64_path = SKILL_DIR / "scripts" / "vendor" / "python_hwpx_whl.b64.txt"
        if not b64_path.is_file():
            raise FileNotFoundError(f"Bundled python-hwpx wheel not found: {b64_path}")
        pkg_dir.mkdir(parents=True, exist_ok=True)
        whl_tmp = _CACHE_DIR / "python_hwpx.whl"
        whl_tmp.write_bytes(base64.b64decode(b64_path.read_text(encoding="ascii")))
        with zipfile.ZipFile(whl_tmp, "r") as zf:
            zf.extractall(pkg_dir)
        whl_tmp.unlink(missing_ok=True)
    if str(pkg_dir) not in sys.path:
        sys.path.insert(0, str(pkg_dir))
    return pkg_dir


def get_asset_path(filename: str) -> Path:
    """Return path to a reference .hwpx asset, decoding from .b64.txt on demand."""
    direct = SKILL_DIR / "assets" / filename
    if direct.is_file():
        return direct
    b64_path = SKILL_DIR / "assets" / f"{filename}.b64.txt"
    if not b64_path.is_file():
        raise FileNotFoundError(f"Asset not found: {filename}")
    assets_cache = _CACHE_DIR / "assets"
    assets_cache.mkdir(parents=True, exist_ok=True)
    out = assets_cache / filename
    if not out.is_file():
        out.write_bytes(base64.b64decode(b64_path.read_text(encoding="ascii")))
    return out


def copy_base_template(dest_dir: Path) -> None:
    """Copy templates/base to dest_dir and restore HWPX standard filenames."""
    shutil.copytree(SKILL_DIR / "templates" / "base", dest_dir)
    for src_rel, dst_rel in [
        ("Contents/content.hpf.xml", "Contents/content.hpf"),
        ("META-INF/container.rdf.xml", "META-INF/container.rdf"),
        ("mimetype.txt", "mimetype"),
    ]:
        s = dest_dir / src_rel
        if s.is_file():
            s.rename(dest_dir / dst_rel)
