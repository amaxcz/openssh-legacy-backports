#!/usr/bin/env python3
"""Build static OpenSSH binaries against musl, OpenSSL, and zlib.

All sources, versions, and hashes are read from sources.lock and config.toml.
Ubuntu source packages are extracted via `dpkg-source -x` (applying all Debian/Ubuntu patches).
Build dependencies are sourced from Ubuntu 26.04 (resolute); OpenSSH itself is the pinned upstream release.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import os
import pwd
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import urllib.request
from pathlib import Path

__version__ = "2026.12.03"

ROOT = Path(__file__).resolve().parent.parent


def run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    """Execute a subprocess command, echo it to stdout, and raise on non-zero exit."""
    assert cmd, "Command list must be non-empty"
    if cwd is not None:
        assert cwd.is_dir(), f"Working directory does not exist: {cwd}"
    print(f"+ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def capture(cmd: list[str], *, cwd: Path | None = None) -> str:
    """Execute a subprocess command and return its captured stdout text."""
    assert cmd, "Command list must be non-empty"
    if cwd is not None:
        assert cwd.is_dir(), f"Working directory does not exist: {cwd}"
    print(f"+ {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, cwd=cwd, check=True, text=True, capture_output=True)
    return res.stdout


def sha256_file(path: Path) -> str:
    """Compute the lowercase hexadecimal SHA-256 digest of a regular file."""
    assert path.is_file(), f"Cannot hash missing file: {path}"
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(url: str, dest: Path) -> None:
    """Download a file from an HTTP(S) URL to `dest` and verify it is non-empty."""
    assert url.startswith(("http://", "https://")), f"Unsupported URL scheme: {url!r}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {url} -> {dest}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "openssh-legacy-backports/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)
    assert dest.is_file() and dest.stat().st_size > 0, f"Downloaded file is empty: {dest}"


def fetch_ubuntu_source(pkg: str, expected_version: str, downloads_dir: Path, src_dir: Path) -> Path:
    """Download an Ubuntu source package via apt-get, verify its .dsc version, and extract it (with Ubuntu patches applied)."""
    assert pkg and expected_version, f"pkg and expected_version must be non-empty: {pkg!r}, {expected_version!r}"
    pkg_dl = downloads_dir / pkg / expected_version
    pkg_dl.mkdir(parents=True, exist_ok=True)
    run(["apt-get", "source", "--download-only", f"{pkg}={expected_version}"], cwd=pkg_dl)

    dsc_files = list(pkg_dl.glob("*.dsc"))
    if len(dsc_files) != 1:
        raise RuntimeError(f"Expected 1 .dsc file for {pkg} in {pkg_dl}, found {len(dsc_files)}")
    dsc_path = dsc_files[0]
    assert dsc_path.is_file(), f"Missing .dsc file: {dsc_path}"
    dsc_text = dsc_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^Version:\s*(\S+)\s*$", dsc_text, re.M)
    if not m or m.group(1) != expected_version:
        got = m.group(1) if m else "<missing>"
        raise RuntimeError(f"Version mismatch for {pkg}: got {got}, expected {expected_version}")

    target = src_dir / f"ubuntu-{pkg}"
    if target.exists():
        shutil.rmtree(target)
    run(["dpkg-source", "-x", str(dsc_path), str(target)])
    assert target.is_dir(), f"dpkg-source did not create expected directory: {target}"
    return target


def fetch_upstream_openssh(lock: dict, downloads_dir: Path, src_dir: Path) -> Path:
    """Fetch and verify the pinned portable OpenSSH release tarball and signature."""
    release = lock["upstream_openssh"]
    archive = downloads_dir / f"openssh-{release['version']}.tar.gz"
    signature = downloads_dir / f"openssh-{release['version']}.tar.gz.asc"
    release_key = downloads_dir / "openssh-RELEASE_KEY.asc"
    for url, path in (
        (release["url"], archive),
        (release["signature_url"], signature),
        (release["release_key_url"], release_key),
    ):
        if not path.is_file():
            download_file(url, path)

    actual_sha = base64.b64encode(hashlib.sha256(archive.read_bytes()).digest()).decode("ascii")
    if actual_sha != release["sha256_base64"]:
        raise RuntimeError(f"SHA-256 mismatch for {archive.name}: got {actual_sha}")
    print(f"Verified SHA-256 for {archive.name}: {actual_sha}", flush=True)

    with tempfile.TemporaryDirectory(prefix="openssh-gpg-") as gpg_home:
        gpg = ["gpg", "--no-options", "--batch", "--homedir", gpg_home]
        run([*gpg, "--import", str(release_key)])
        status = capture([*gpg, "--no-auto-key-retrieve", "--status-fd", "1",
                          "--verify", str(signature), str(archive)])
    signers = [line.split() for line in status.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    expected = release["release_key_fingerprint"]
    if not any(fields[2] == expected or (len(fields) >= 12 and fields[11] == expected)
               for fields in signers):
        raise RuntimeError(f"OpenSSH release signature is not from pinned key {expected}")

    unpacked = src_dir / f"openssh-{release['version']}"
    if unpacked.exists():
        shutil.rmtree(unpacked)
    unpacked.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as tf:
        roots = {member.name.split("/", 1)[0] for member in tf.getmembers() if member.name}
        if len(roots) != 1:
            raise RuntimeError(f"Unexpected OpenSSH archive layout: {sorted(roots)}")
        root_name = next(iter(roots))
        tf.extractall(unpacked, filter="data")
    source = unpacked / root_name
    if not source.is_dir():
        raise RuntimeError(f"Missing extracted OpenSSH source directory: {source}")
    return source


def verify_static_elf(binary: Path) -> None:
    """Assert that `binary` is a static ELF with a non-executable stack."""
    assert binary.is_file(), f"Missing ELF binary to verify: {binary}"
    phdrs = capture(["readelf", "-lW", str(binary)])
    if "INTERP" in phdrs:
        raise RuntimeError(f"Binary {binary} has PT_INTERP (not static)")
    stack_lines = [line for line in phdrs.splitlines() if "GNU_STACK" in line]
    if not stack_lines or any("RWE" in line for line in stack_lines):
        raise RuntimeError(f"Binary {binary} has executable or missing GNU_STACK: {stack_lines}")
    dyn = capture(["readelf", "-dW", str(binary)])
    for line in dyn.splitlines():
        if "(NEEDED)" in line:
            raise RuntimeError(f"Binary {binary} has dynamic dependency: {line}")
    print(f"Verified static ELF (no PT_INTERP, no NEEDED, NX GNU_STACK): {binary}", flush=True)


def sysroot_env(cc: Path, cflags: str, sysroot: Path) -> dict[str, str]:
    """Build an isolated environment pointing compilers and pkg-config strictly at `sysroot`."""
    env = os.environ.copy()
    env["CC"] = str(cc)
    env["CFLAGS"] = cflags
    env["CPPFLAGS"] = f"-I{sysroot / 'include'}"
    env["LDFLAGS"] = f"-L{sysroot / 'lib'}"
    env["PKG_CONFIG"] = "pkg-config --static"
    env["PKG_CONFIG_LIBDIR"] = f"{sysroot / 'lib' / 'pkgconfig'}:{sysroot / 'share' / 'pkgconfig'}"
    env["PKG_CONFIG_PATH"] = ""
    return env


def copy_build_tree(src: Path, build_dir: Path, name: str) -> Path:
    """Create a fresh working copy of `src` under `build_dir / name`."""
    assert src.is_dir(), f"Missing source directory: {src}"
    bdir = build_dir / name
    if bdir.exists():
        shutil.rmtree(bdir)
    shutil.copytree(src, bdir, symlinks=True)
    return bdir


def build_musl(musl_src: Path, musl_dir: Path, build_dir: Path, cpu_flags: str, jobs: int) -> Path:
    """Build musl libc, expose Linux UAPI headers, create the musl-cc wrapper, and smoke-test static linking."""
    assert musl_src.is_dir(), f"Missing musl source directory: {musl_src}"
    assert jobs >= 1, f"jobs must be >= 1, got {jobs}"
    bdir = copy_build_tree(musl_src, build_dir, "musl")
    env = os.environ.copy()
    env["CFLAGS"] = cpu_flags
    run(
        ["./configure", f"--prefix={musl_dir}", f"--syslibdir={musl_dir / 'lib'}"],
        cwd=bdir,
        env=env,
    )
    no_regen = ["ACLOCAL=true", "AUTOMAKE=true", "AUTOCONF=true", "AUTOHEADER=true", "MAKEINFO=true"]
    run(["make", f"-j{jobs}", *no_regen], cwd=bdir, env=env)
    run(["make", "install", *no_regen], cwd=bdir, env=env)

    specs = musl_dir / "lib" / "musl-gcc.specs"
    if not specs.exists():
        raise RuntimeError(f"Missing musl-gcc.specs at {specs}")

    musl_inc = musl_dir / "include"
    for name, target in [
        ("linux", Path("/usr/include/linux")),
        ("asm-generic", Path("/usr/include/asm-generic")),
        ("asm", Path("/usr/include/x86_64-linux-gnu/asm")),
    ]:
        link = musl_inc / name
        if target.exists() and not link.exists() and not link.is_symlink():
            link.symlink_to(target)

    wrapper = build_dir / "musl-cc"
    wrapper.write_text(f'#!/bin/sh\nexec gcc -specs "{specs}" "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)

    hello_c = build_dir / "hello.c"
    hello_bin = build_dir / "hello"
    hello_c.write_text('#include <stdio.h>\nint main(void){puts("musl-ok");return 0;}\n', encoding="utf-8")
    run([str(wrapper), "-static", *cpu_flags.split(), str(hello_c), "-o", str(hello_bin)])
    verify_static_elf(hello_bin)
    out = capture([str(hello_bin)]).strip()
    if out != "musl-ok":
        raise RuntimeError(f"Unexpected musl hello output: {out!r}")
    return wrapper


def install_fortify_headers(
    lock: dict,
    downloads_dir: Path,
    src_dir: Path,
    sysroot: Path,
    build_dir: Path,
    cc: Path,
    cpu_flags: str,
) -> Path:
    """Download, verify, install fortify-headers into sysroot, and verify runtime overflow trapping."""
    assert cc.is_file(), f"Missing musl compiler wrapper: {cc}"
    fh = lock["fortify_headers"]
    tarball = downloads_dir / f"fortify-headers-{fh['version']}.tar.gz"
    if not tarball.exists():
        download_file(fh["url"], tarball)
    actual_sha = sha256_file(tarball)
    expected_sha = fh["sha256"].lower()
    if actual_sha != expected_sha:
        raise RuntimeError(f"SHA-256 mismatch for {tarball.name}: got {actual_sha}, expected {expected_sha}")
    print(f"Verified SHA-256 for fortify-headers: {actual_sha}", flush=True)

    target = src_dir / "fortify-headers"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, "r:gz") as tf:
        tf.extractall(target, filter="data")
    subdirs = [p for p in target.iterdir() if p.is_dir()]
    if len(subdirs) != 1:
        raise RuntimeError(f"Expected single root directory in {tarball.name}, found {len(subdirs)}")
    inc_src = subdirs[0] / "include"
    assert inc_src.is_dir(), f"Missing include directory in fortify-headers: {inc_src}"

    fortify_inc = sysroot / "include" / "fortify"
    if fortify_inc.exists():
        shutil.rmtree(fortify_inc)
    shutil.copytree(inc_src, fortify_inc)

    test_c = build_dir / "fortify_test.c"
    test_bin = build_dir / "fortify_test"
    test_c.write_text(
        "#include <string.h>\n"
        "int main(int argc, char **argv) {\n"
        "    char dst[4];\n"
        "    volatile int n = argc + 7;\n"
        '    memcpy(dst, "0123456789abcdef", (size_t)n);\n'
        "    return dst[0];\n"
        "}\n",
        encoding="utf-8",
    )
    run(
        [
            str(cc),
            "-static",
            *cpu_flags.split(),
            "-isystem",
            str(fortify_inc),
            "-D_FORTIFY_SOURCE=2",
            str(test_c),
            "-o",
            str(test_bin),
        ]
    )
    proc = subprocess.run([str(test_bin)], capture_output=True, check=False)
    if proc.returncode == 0:
        raise RuntimeError("fortify-headers negative test did not trap on out-of-bounds memcpy")
    print(f"Verified fortify-headers runtime trap (exit code {proc.returncode})", flush=True)
    return fortify_inc


def build_zlib(src: Path, sysroot: Path, build_dir: Path, cc: Path, cflags: str, jobs: int) -> None:
    bdir = copy_build_tree(src, build_dir, "zlib")
    env = sysroot_env(cc, cflags, sysroot)
    run(["./configure", "--static", f"--prefix={sysroot}"], cwd=bdir, env=env)
    run(["make", f"-j{jobs}"], cwd=bdir, env=env)
    run(["make", "install"], cwd=bdir, env=env)
    assert (sysroot / "lib" / "libz.a").is_file(), "zlib install did not produce libz.a"


def build_openssl(src: Path, sysroot: Path, build_dir: Path, cc: Path, cpu_flags: str, jobs: int) -> None:
    bdir = copy_build_tree(src, build_dir, "openssl")
    env = sysroot_env(cc, cpu_flags, sysroot)
    run(
        [
            "./Configure",
            "linux-x86_64",
            "no-shared",
            "no-module",
            "no-dso",
            "no-tests",
            f"--prefix={sysroot}",
            "--libdir=lib",
            "--openssldir=/etc/ssl",
            *cpu_flags.split(),
        ],
        cwd=bdir,
        env=env,
    )
    run(["make", f"-j{jobs}"], cwd=bdir, env=env)
    run(["make", "install_sw"], cwd=bdir, env=env)
    assert (sysroot / "lib" / "libssl.a").is_file(), "openssl install did not produce libssl.a"
    assert (sysroot / "lib" / "libcrypto.a").is_file(), "openssl install did not produce libcrypto.a"


def build_openssh(
    openssh_src: Path,
    sysroot: Path,
    build_dir: Path,
    cc: Path,
    cflags: str,
    jobs: int,
    cfg: dict,
    build_version: str,
) -> Path:
    """Configure and build static OpenSSH tools against the musl sysroot."""
    upstream_ver, debian_revision = build_version.split("-", 1)
    vendor_suffix = cfg["package"]["version_suffix"]
    debian_revision_prefix = f"1~{vendor_suffix}"
    if debian_revision == debian_revision_prefix:
        vendor_revision = f"{vendor_suffix}-1"
    elif debian_revision.startswith(debian_revision_prefix + "."):
        timestamp = debian_revision[len(debian_revision_prefix) + 1 :]
        vendor_revision = f"{vendor_suffix}-1~{timestamp}"
    else:
        raise RuntimeError(
            f"Cannot format OpenSSH build version from Debian package version {build_version!r}"
        )
    ssh_build_version = f"OpenSSH_{upstream_ver} {vendor_revision}"
    bdir = copy_build_tree(openssh_src, build_dir, "openssh")
    pw_fix = "MIN_PASSWORD_HASH_LEN"
    auth_source = bdir / "auth-passwd.c"
    if not auth_source.is_file() or pw_fix not in auth_source.read_text(encoding="utf-8", errors="replace"):
        patch_file = ROOT / "patches" / "alpine" / "openssh" / "pw.patch"
        if not patch_file.is_file():
            raise RuntimeError(
                "Upstream OpenSSH source lacks the musl password-authentication fix. "
                "Add Alpine's pw.patch under patches/alpine/openssh/ before building sshd."
            )
        run(["patch", "-p1", "--forward", "--input", str(patch_file)], cwd=bdir)
        if pw_fix not in auth_source.read_text(encoding="utf-8", errors="replace"):
            raise RuntimeError("Alpine pw.patch did not add MIN_PASSWORD_HASH_LEN")

    dsa_patch = ROOT / "patches" / "openssh" / "reenable-dsa-10.6.patch"
    profile_patch = ROOT / "patches" / "openssh" / "legacy-profile.patch"
    defaults_patch = ROOT / "patches" / "openssh" / "legacy-algorithm-defaults.patch"
    hybrid_preference_patch = ROOT / "patches" / "openssh" / "prefer-hybrid-signatures.patch"
    build_id_patch = ROOT / "patches" / "openssh" / "build-id.patch"
    accounting_patch = ROOT / "patches" / "openssh" / "session-accounting.patch"
    lastlog_abi_patch = ROOT / "patches" / "openssh" / "lastlog-abi.patch"
    required_patches = (
        build_id_patch,
        accounting_patch,
        lastlog_abi_patch,
        dsa_patch,
        profile_patch,
        defaults_patch,
        hybrid_preference_patch,
    )
    for patch_file in required_patches:
        if not patch_file.is_file():
            raise FileNotFoundError(f"Missing required OpenSSH patch: {patch_file}")
    version_header = bdir / "version.h"
    version_text = version_header.read_text(encoding="utf-8")
    if "#define SSH_BUILD_VERSION" in version_text:
        raise RuntimeError("Upstream version.h unexpectedly defines SSH_BUILD_VERSION")
    version_header.write_text(
        version_text + f'\n#define SSH_BUILD_VERSION "{ssh_build_version}"\n',
        encoding="utf-8",
    )
    for patch_file in required_patches:
        run(["patch", "-p1", "--forward", "--fuzz=0", "--input", str(patch_file)], cwd=bdir)

    env = sysroot_env(cc, cflags, sysroot)
    env["CPPFLAGS"] = (
        env.get("CPPFLAGS", "")
        + " -DWITH_DSA -DOPENSSH_LEGACY_ACCOUNTING -DDISABLE_LOGIN"
        + " -DDISABLE_UTMPX -DDISABLE_WTMPX -DDISABLE_PUTUTLINE -DDISABLE_PUTUTXLINE"
    ).strip()
    env["LDFLAGS"] = f"-static -Wl,-z,noexecstack -L{sysroot / 'lib'}"
    env["LIBS"] = "-lcrypto -lz"
    configure = [
        "./configure",
        "--host=x86_64-linux-musl",
        "--build=x86_64-linux-gnu",
        "--prefix=/usr",
        "--libexecdir=/usr/lib/openssh",
        "--sysconfdir=/etc/ssh",
        f"--with-ssl-dir={sysroot}",
        f"--with-zlib={sysroot}",
        "--with-privsep-path=/var/empty",
        "--with-privsep-user=sshd",
        "--without-pam",
        "--without-kerberos5",
        "--without-selinux",
        "--with-xauth=/usr/bin/xauth",
    ]
    run(configure, cwd=bdir, env=env)
    run(["make", f"-j{jobs}"], cwd=bdir, env=env)

    # Keep the accounting patch buildable when its glibc ABI adapter is off.
    # This compiles the native-ABI fallback using the same configured headers.
    makefile = bdir / "Makefile"
    makefile_text = makefile.read_text(encoding="utf-8")
    abi_define = "-DOPENSSH_LEGACY_ACCOUNTING"
    if abi_define not in makefile_text:
        raise RuntimeError("OpenSSH Makefile is missing the legacy accounting define")
    makefile.write_text(makefile_text.replace(abi_define, ""), encoding="utf-8")
    try:
        run(["make", "-B", "loginrec.o"], cwd=bdir, env=env)
    finally:
        makefile.write_text(makefile_text, encoding="utf-8")
    run(["make", "-B", "loginrec.o"], cwd=bdir, env=env)

    dist = build_dir.parent / "dist"
    for binary_name in cfg["package"]["files"].values():
        candidates = [bdir / binary_name, bdir / "ssh" / binary_name, bdir / "sftp-server" / binary_name]
        binary = next((candidate for candidate in candidates if candidate.is_file()), None)
        if binary is None:
            raise RuntimeError(f"OpenSSH build did not produce expected binary: {binary_name}")
        verify_static_elf(binary)
        target = dist / binary_name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(binary, target)
        run(["strip", "--strip-unneeded", str(target)])
        verify_static_elf(target)

    ssh_v = subprocess.run([str(dist / "ssh"), "-V"], text=True, capture_output=True, check=True)
    sshd_v = subprocess.run([str(dist / "sshd"), "-V"], text=True, capture_output=True, check=True)
    expected_build_version = ssh_build_version
    for binary_name, result in (("ssh", ssh_v), ("sshd", sshd_v)):
        version_output = result.stdout + result.stderr
        if expected_build_version not in version_output:
            raise RuntimeError(f"{binary_name} -V does not report build version {expected_build_version!r}")
    accounting_configs = (
        ("", ("utmp no", "wtmp no", "recordlastlog no")),
        ("Utmp yes\nWtmp no\n", ("utmp yes", "wtmp no", "recordlastlog no")),
        ("Utmp no\nWtmp yes\n", ("utmp no", "wtmp yes", "recordlastlog no")),
        ("RecordLastLog yes\n", ("utmp no", "wtmp no", "recordlastlog yes")),
    )
    with tempfile.TemporaryDirectory(prefix="openssh-accounting-") as temp_dir:
        temp_path = Path(temp_dir)
        host_key = temp_path / "host_ed25519"
        run([str(dist / "ssh-keygen"), "-q", "-t", "ed25519", "-N", "", "-f", str(host_key)])
        try:
            pwd.getpwnam("sshd")
        except KeyError:
            if os.geteuid() != 0:
                raise RuntimeError(
                    "sshd -T accounting checks require the configured "
                    "sshd privilege-separation user"
                )
            adduser = shutil.which("adduser")
            useradd = shutil.which("useradd")
            if adduser is not None:
                run(
                    [
                        adduser,
                        "--system",
                        "--group",
                        "--no-create-home",
                        "--home",
                        "/var/empty",
                        "--shell",
                        "/bin/false",
                        "sshd",
                    ]
                )
            elif useradd is not None:
                run(
                    [
                        useradd,
                        "--system",
                        "--no-create-home",
                        "--home-dir",
                        "/var/empty",
                        "--shell",
                        "/bin/false",
                        "sshd",
                    ]
                )
            else:
                raise RuntimeError(
                    "Cannot create sshd privilege-separation user "
                    "for sshd -T checks"
                )
        Path("/var/empty").mkdir(parents=True, exist_ok=True)
        Path("/var/empty").chmod(0o755)
        for config_text, expected in accounting_configs:
            config_path = temp_path / "sshd_config"
            config_path.write_text(f"HostKey {host_key}\n" + config_text, encoding="utf-8")
            result = subprocess.run(
                [str(dist / "sshd"), "-T", "-f", str(config_path)],
                text=True,
                capture_output=True,
            )
            if result.returncode != 0:
                raise RuntimeError(f"sshd rejected accounting settings: {result.stderr.strip()}")
            dumped_settings = {line.lower() for line in result.stdout.splitlines()}
            for setting in expected:
                if setting.lower() not in dumped_settings:
                    raise RuntimeError(f"sshd -T did not report {setting!r}")
    (dist / "ssh-V.txt").write_text(ssh_v.stdout + ssh_v.stderr, encoding="utf-8")
    print((dist / "ssh-V.txt").read_text(encoding="utf-8"), flush=True)
    (dist / "sshd-V.txt").write_text(sshd_v.stdout + sshd_v.stderr, encoding="utf-8")
    print((dist / "sshd-V.txt").read_text(encoding="utf-8"), flush=True)
    return dist


def main() -> int:
    """Verify locked Ubuntu sources, build musl and static dependencies, then compile OpenSSH."""
    parser = argparse.ArgumentParser(description="Build static musl OpenSSH client and server binaries.")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "work")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    parser.add_argument("--skip-apt-update", action="store_true")
    parser.add_argument("--timestamp", default=None, help="UTC package timestamp YYYYMMDD.HHMM")
    args = parser.parse_args()
    assert args.jobs >= 1, f"jobs must be >= 1, got {args.jobs}"

    cfg_path = ROOT / "config.toml"
    lock_path = ROOT / "sources.lock"
    if not cfg_path.is_file() or not lock_path.is_file():
        raise FileNotFoundError(f"Missing config.toml or sources.lock in {ROOT}")
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))

    timestamp = args.timestamp or datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d.%H%M")
    assert len(timestamp) == 13 and timestamp[8] == ".", f"Timestamp must match YYYYMMDD.HHMM, got {timestamp!r}"
    package_cfg = cfg["package"]
    upstream_version = lock["upstream_openssh"]["version"]
    if package_cfg.get("append_timestamp", True):
        build_version = f"{upstream_version}-1~{package_cfg['version_suffix']}.{timestamp}"
    else:
        build_version = f"{upstream_version}-1~{package_cfg['version_suffix']}"

    work = args.work_dir.resolve()
    downloads, sources, build = work / "downloads", work / "src", work / "build"
    musl_dir, sysroot, dist = work / "musl", work / "sysroot", work / "dist"
    for directory in (musl_dir, sysroot, dist):
        if directory.exists():
            shutil.rmtree(directory)
    for directory in (downloads, sources, build, musl_dir, sysroot, dist):
        directory.mkdir(parents=True, exist_ok=True)
    (dist / "package-timestamp.txt").write_text(timestamp + "\n", encoding="utf-8")
    if not args.skip_apt_update:
        run(["apt-get", "update"])

    ubuntu_srcs: dict[str, Path] = {}
    for name, info in lock["ubuntu_sources"].items():
        if info["version"] == "0":
            raise RuntimeError("sources.lock is unresolved; run scripts/resolve_sources.py --use-apt --write")
        ubuntu_srcs[name] = fetch_ubuntu_source(info["package"], info["version"], downloads, sources)

    cpu_flags = cfg["build"]["cpu_flags"]
    cc = build_musl(ubuntu_srcs["musl"], musl_dir, build, cpu_flags, args.jobs)
    fortify_inc = install_fortify_headers(lock, downloads, sources, sysroot, build, cc, cpu_flags)
    lib_cflags = f"{cpu_flags} -isystem {fortify_inc} -D_FORTIFY_SOURCE=2"
    build_zlib(ubuntu_srcs["zlib"], sysroot, build, cc, lib_cflags, args.jobs)
    build_openssl(ubuntu_srcs["openssl"], sysroot, build, cc, lib_cflags, args.jobs)

    openssh_cflags = f"{cpu_flags} -isystem {sysroot / 'include' / 'fortify'} -D_FORTIFY_SOURCE=2"
    openssh_src = fetch_upstream_openssh(lock, downloads, sources)
    build_openssh(openssh_src, sysroot, build, cc, openssh_cflags, args.jobs, cfg, build_version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
