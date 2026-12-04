#!/usr/bin/env python3
"""Package static OpenSSH executables into a legacy-compatible .deb."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import lzma
import os
import re
import shutil
import stat
import sys
import tarfile
import tomllib
from pathlib import Path

__version__ = "2026.12.03"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from deb_utils import write_deb_archive  # noqa: E402


def upstream_version_from_ubuntu(ubuntu_ver: str) -> str:
    """Extract upstream version from a Debian/Ubuntu source version (e.g. '8.12.1-1ubuntu2' -> '8.12.1')."""
    assert ubuntu_ver, "ubuntu_ver must be non-empty"
    no_epoch = ubuntu_ver.split(":", 1)[-1]
    return re.split(r"[-+~]", no_epoch, maxsplit=1)[0] if "-" in no_epoch else no_epoch


def stage_package_root(work_dir: Path, cfg: dict, lock: dict) -> Path:
    """Stage OpenSSH binaries and build metadata into a clean package root."""
    pkg_name = cfg["package"]["name"]
    pkg_root = work_dir / "pkg_root"
    if pkg_root.exists():
        shutil.rmtree(pkg_root)

    doc_dir = pkg_root / "usr" / "share" / "doc" / pkg_name
    doc_dir.mkdir(parents=True, exist_ok=True)
    (pkg_root / "var" / "empty").mkdir(parents=True, exist_ok=True)
    for install_path, binary_name in cfg["package"]["files"].items():
        source = work_dir / "dist" / binary_name
        if not source.is_file():
            raise FileNotFoundError(f"Missing built OpenSSH binary: {source}")
        target = pkg_root / install_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        target.chmod(0o755)
    (pkg_root / "usr/lib/sftp-server").symlink_to("openssh/sftp-server")
    package_assets = {
        "ssh.service": ("lib/systemd/system/ssh.service", 0o644),
        "ssh.init": ("etc/init.d/ssh", 0o755),
        "sshd_config": (f"usr/share/{pkg_name}/sshd_config", 0o644),
    }
    for asset, (install_path, mode) in package_assets.items():
        source = ROOT / "packaging" / asset
        if not source.is_file():
            raise FileNotFoundError(f"Missing package integration file: {source}")
        target = pkg_root / install_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        target.chmod(mode)
    for name in ("ssh-V.txt", "sshd-V.txt"):
        info = work_dir / "dist" / name
        if info.is_file():
            shutil.copy2(info, doc_dir / name)
            (doc_dir / name).chmod(0o644)

    return pkg_root


def build_data_tar_xz(pkg_root: Path, xz_preset: int) -> tuple[bytes, int, list[tuple[str, str]]]:
    """Create GNU-format `data.tar.xz` from `pkg_root` and compute Installed-Size (KiB) and md5sums."""
    assert pkg_root.is_dir(), f"Missing pkg_root directory: {pkg_root}"
    assert 0 <= xz_preset <= 9, f"xz_preset must be in 0..9, got {xz_preset}"

    tar_buf = io.BytesIO()
    total_bytes = 0
    md5sums: list[tuple[str, str]] = []

    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        root_ti = tarfile.TarInfo("./")
        root_ti.type = tarfile.DIRTYPE
        root_ti.mode = 0o755
        root_ti.uid = 0
        root_ti.gid = 0
        root_ti.uname = "root"
        root_ti.gname = "root"
        tf.addfile(root_ti)

        for cur_root, dirs, files in os.walk(pkg_root):
            dirs.sort()
            files.sort()
            cur_path = Path(cur_root)
            rel_dir = cur_path.relative_to(pkg_root)
            if str(rel_dir) != ".":
                ti = tarfile.TarInfo(f"./{rel_dir.as_posix()}/")
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o755
                ti.uid = 0
                ti.gid = 0
                ti.uname = "root"
                ti.gname = "root"
                tf.addfile(ti)

            for fname in files:
                fpath = cur_path / fname
                rel_file = (rel_dir / fname).as_posix() if str(rel_dir) != "." else fname
                ti = tarfile.TarInfo(f"./{rel_file}")
                ti.uid = 0
                ti.gid = 0
                ti.uname = "root"
                ti.gname = "root"
                if fpath.is_symlink():
                    ti.type = tarfile.SYMTYPE
                    ti.mode = 0o777
                    ti.linkname = os.readlink(fpath)
                    tf.addfile(ti)
                    continue

                data = fpath.read_bytes()
                total_bytes += len(data)
                md5sums.append((hashlib.md5(data).hexdigest(), rel_file))
                ti.size = len(data)
                ti.mode = stat.S_IMODE(fpath.stat().st_mode)
                tf.addfile(ti, io.BytesIO(data))

    xz_bytes = lzma.compress(tar_buf.getvalue(), format=lzma.FORMAT_XZ, preset=xz_preset)
    installed_kb = max(1, (total_bytes + 1023) // 1024)
    assert md5sums, "Expected at least one regular file for md5sums"
    return xz_bytes, installed_kb, md5sums


def build_control_tar_gz(
    cfg: dict,
    version: str,
    installed_kb: int,
    md5sums: list[tuple[str, str]],
) -> bytes:
    """Build GNU-format control.tar.gz containing control and md5sums."""
    assert version, "Package version must be non-empty"
    assert installed_kb >= 1, f"installed_kb must be >= 1, got {installed_kb}"
    assert md5sums, "md5sums list must be non-empty"
    pkg = cfg["package"]
    apt_cfg = cfg["apt"]
    suggests = pkg.get("suggests", [])
    suggests_line = f"Suggests: {', '.join(suggests)}\n" if suggests else ""

    control_text = (
        f"Package: {pkg['name']}\n"
        f"Version: {version}\n"
        f"Architecture: {pkg['architecture']}\n"
        f"Maintainer: {pkg['maintainer']}\n"
        f"Installed-Size: {installed_kb}\n"
        f"Provides: {', '.join(pkg['provides'])}\n"
        f"{suggests_line}"
        f"Conflicts: {', '.join(pkg['replaces'])}\n"
        f"Replaces: {', '.join(pkg['replaces'])}\n"
        f"Section: {pkg['section']}\n"
        f"Priority: {pkg['priority']}\n"
        f"Homepage: {apt_cfg['homepage']}\n"
        "Description: Static OpenSSH client and server for legacy Debian/Ubuntu\n"
        " Upstream OpenSSH executables statically linked with musl, OpenSSL\n"
        " and zlib for legacy amd64 systems.\n"
    )

    entries: list[tuple[str, bytes, int]] = [
        ("control", control_text.encode("utf-8"), 0o644),
        ("conffiles", b"/etc/init.d/ssh\n", 0o644),
        ("md5sums", ("".join(f"{digest}  {rel}\n" for digest, rel in md5sums)).encode("utf-8"), 0o644),
    ]
    for name in ("postinst", "prerm", "postrm"):
        script = ROOT / "packaging" / name
        if not script.is_file():
            raise FileNotFoundError(f"Missing maintainer script: {script}")
        entries.append((name, script.read_bytes(), 0o755))

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
        for name, data, mode in entries:
            ti = tarfile.TarInfo(f"./{name}")
            ti.type = tarfile.REGTYPE
            ti.size = len(data)
            ti.mode = mode
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def main() -> int:
    """CLI entrypoint: stage package root, build data/control archives, and write the .deb file."""
    parser = argparse.ArgumentParser(description="Package static OpenSSH into a legacy-compatible .deb.")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "work")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--timestamp", default=None, help="UTC timestamp YYYYMMDD.HHMM")
    args = parser.parse_args()

    cfg_path = ROOT / "config.toml"
    lock_path = ROOT / "sources.lock"
    if not cfg_path.is_file() or not lock_path.is_file():
        raise FileNotFoundError(f"Missing config.toml or sources.lock in {ROOT}")
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))

    work = args.work_dir.resolve()
    pkg_cfg = cfg["package"]
    openssh_ver = lock["upstream_openssh"]["version"]
    timestamp_file = work / "dist" / "package-timestamp.txt"
    ts = args.timestamp or (
        timestamp_file.read_text(encoding="utf-8").strip()
        if timestamp_file.is_file()
        else datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d.%H%M")
    )
    assert len(ts) == 13 and ts[8] == ".", f"Timestamp must match YYYYMMDD.HHMM, got {ts!r}"
    if pkg_cfg.get("append_timestamp", True):
        deb_ver = f"{openssh_ver}-1+{pkg_cfg['version_suffix']}.{ts}"
    else:
        deb_ver = f"{openssh_ver}-1+{pkg_cfg['version_suffix']}"

    pkg_root = stage_package_root(work, cfg, lock)
    data_xz, installed_kb, md5sums = build_data_tar_xz(pkg_root, pkg_cfg["xz_preset"])
    control_gz = build_control_tar_gz(cfg, deb_ver, installed_kb, md5sums)

    out_dir = (args.output_dir or (work / "dist")).resolve()
    deb_name = f"{pkg_cfg['name']}_{deb_ver}_{pkg_cfg['architecture']}.deb"
    deb_path = out_dir / deb_name
    write_deb_archive(deb_path, control_gz, data_xz, data_member_name="data.tar.xz")
    assert deb_path.is_file() and deb_path.stat().st_size > 0, f"Generated .deb missing or empty: {deb_path}"
    print(f"Built {deb_path} ({deb_path.stat().st_size} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
