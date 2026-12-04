# OpenSSH Legacy Backports

> [!WARNING]
> This project is under heavy development.

**Same horse. New shoes.**

[Project website and APT repository](https://openssh-legacy-backports.dont-stop-me-now.com/)

Run the current pinned upstream OpenSSH release on older Debian and Ubuntu systems without replacing their `glibc` or system OpenSSL. The client, server, and SFTP tools are built as static `musl` binaries for the x86-64-v1 CPU baseline and packaged in a legacy-compatible `.deb`.

OpenSSH itself comes from the signed portable upstream release. `musl`, OpenSSL, and `zlib` come from pinned Ubuntu 26.04 LTS (`resolute`) source packages, with Ubuntu patches applied. Exact versions and verification data are in [sources.lock](sources.lock).

## Why this project exists

A security upgrade should leave you in control of the machine you're securing. If it cuts off the only working management path, it also takes away the means to verify the change, apply the next fix, or roll back. Keeping that path available is part of the security work, whether the old key can eventually be replaced or has to stay for the life of the equipment.

OpenSSH Legacy Backports is for machines that still carry production traffic or run deployment jobs after their operating systems have stopped receiving regular updates. A Debian 8 server may be the only way into a rack. A switch it manages may still use the DSA host key it shipped with. Replacing the OS, the runner image, and the switch in one maintenance window may be impractical.

Upstream OpenSSH removed capabilities that deployments still in service depended on. When 10.0 removed DSA, those deployments lost the option of taking the new server as shipped and using it with an existing DSA identity. The key can be fixed in an appliance's firmware, a terminal can have the fingerprint sealed into its trust store, or a recovery system can depend on an SSH implementation that only knows the older algorithms. The constraint can be anywhere along the connection, and the operator maintaining `sshd` may have little control over it.

A server that still uses an `ssh-dss` host key benefits from fixes in the code that handles incoming connections, authentication and sessions. OpenSSH Legacy Backports carries DSA support forward into a newer release so the operator can install those fixes even if the key will stay in use for the life of the equipment.

Only the administrator responsible for keeping a service running can decide how to upgrade it without compromising its reliability. They know which machines have a console, which jobs run unattended, which clients depend on a fixed key, and how recovery works if a connection fails. This package gives that administrator a way to update OpenSSH while preserving the connections the service still needs. They decide what can change in this maintenance window and what has to stay in service.

Picture the end of a maintenance window. The package has installed, and you're still logged in through the session you opened before the upgrade. Now you open a second connection. On that login rests a practical decision about whether you can close the first session and hand the system back. The next scheduled job depends on the same thing. So does an automated agent asked to check the host, finish the rollout, or put it back the way it was.

### Upgrading one machine in an isolated network

A runner connects to the server, checks its host key against `known_hosts`, copies an artifact, and runs the deployment command. The server may then open another SSH connection to the equipment it manages. A change to either connection can stop the job. The runner, the server, and the equipment can belong to three teams with three maintenance schedules. The appliance at the far end may have no firmware update available.

When a new `sshd` drops DSA, an existing key file on disk does the runner no good. The server needs to be able to sign with that key. Generating a replacement changes the fingerprint, so the runner rejects the connection until its trust file is updated. The reverse problem appears when updating the runner's client first. Its new defaults may exclude the only host signature the server can offer. Either way, the job stops before it can copy the artifact or run the first command.

Regenerating a key takes seconds. Rolling it out is a change on both ends of a production connection. A new host key has to be verified and distributed to every runner that pins the old one. That trusted copy might live in a runner image, a CI variable, or a separately managed `known_hosts` file. If the upgrade also drops the signature used by a service account's login key, the server can reject the job at user authentication even after the host key check succeeds. Rotating that login key means updating the credentials available to the job and authorizing the corresponding public key on its targets. Keeping the existing host key usable lets you do the SSH upgrade and the key rollout in separate windows, with time to verify the new key and update clients while the old management path still works.

The same package update can affect the second connection. An appliance that only offers Group 1 and RSA/SHA-1 can become unreachable from the upgraded server even if the runner still gets in. If the deployment and rollback both go through SSH, recovering can mean arranging console access just to undo a package change. In an isolated network, even updating the runner's trust file or image may have to wait for another release window.

The project is built around upgrading one machine at a time. The server keeps the config and keys already on disk, starts under the service manager already on the host, and can present the same fingerprint after the upgrade. The client can still negotiate with the equipment behind it. That leaves room to schedule key rotation, a runner refresh, or hardware replacement as separate jobs. It also means the person on call still has a way back in when something else goes wrong.

### When a contained server has to be opened up

Ten years ago, someone made a sensible decision about an old website. The application had stopped receiving fixes, so the administrator put it behind a firewall and served it through a reverse proxy. It kept doing its job. Then the business needed records that existed only on that machine, a bug fixed, or a replacement for a service that people still used every day.

By then, three administrators had come and gone. The old credentials were gone and the deployment notes stopped halfway through the procedure. The developers needed a shell, logs, and a way to move gigabytes of data. Or an urgent backup had to run from a new storage host outside the old network, pulling files over SFTP or running `rsync` over SSH. A contractor brought in for the migration might get direct access to that one box precisely because the company wants to keep them off its corporate VPN.

Even when there is a VPN, the tunnel can drop in the middle of a transfer, or the team can reach the server but still be unable to use a port the job needs. So someone approves direct SSH to a public IP, or widens an existing firewall allowlist, “just until Friday.” Six months later the backup still runs, the contractor has moved on, and nobody wants to delete a firewall rule when they cannot tell what will break.

The website is still behind the reverse proxy. The temporary rule has opened a separate path to the host, and anyone who can reach the SSH port can send packets that the old `sshd` has to parse before it checks a password or key. The administrator had accepted the risk of running the old application within its original limits. Now they also have to account for a daemon that may have gone years without fixes. If the distribution no longer ships OpenSSH security updates, `apt-get upgrade` cannot supply those fixes, and a package built for a newer release may need a newer `glibc`.

OpenSSH Legacy Backports lets the administrator update that SSH daemon without replacing the host's `glibc` or rebuilding the server. They can keep the web application behind the proxy, limit who can reach SSH, and decide when the extra access ends. The people pulling the backups or finishing the migration can get on with the work using an OpenSSH build that includes newer fixes.

**Public Web & APT Repository** *(served from this repository's `gh-pages` branch via GitHub Pages + Cloudflare)*:
- **HTTPS** *(Debian 9+, Ubuntu 16.04+, Linux Mint)*: https://openssh-legacy-backports.dont-stop-me-now.com/
- **Plain HTTP** *(Debian 7–8, Ubuntu 12.04–14.04, outdated CA stores)*: http://openssh-legacy-backports.dont-stop-me-now.com/

## Supported systems

Packages target `amd64`. Debian 7–11, Ubuntu 12.04–20.04, and corresponding Linux Mint releases are compatibility targets. Builds run in Ubuntu 26.04 LTS in GitHub Actions; the older target distributions are not all individually tested.

Debian 10 (Buster) remains a compatibility target. Debian's own LTS support for Buster ended on June 30, 2024. [Debian announcement](https://www.debian.org/News/2024/20240615)

The server build uses seccomp before user authentication. Stock Linux 3.2 lacks the required interfaces. Linux 3.5 introduced `NO_NEW_PRIVS` and seccomp filters, and the running kernel must have filter support enabled. This is a prerequisite. Test a new SSH login on the actual kernel before closing your current session. [OpenSSH 10.4 release notes](https://www.openssh.org/releasenotes.html#10.4)

## What the package contains

- **OpenSSH tools:** `ssh`, `scp`, `sftp`, `ssh-add`, `ssh-agent`, `ssh-keygen`, `ssh-keyscan`, `sshd`, `sshd-session`, `sshd-auth`, `ssh-keysign`, `sftp-server`, and OpenSSH helper binaries.
- **Static binaries:** linked to `musl`, OpenSSL, and `zlib`, with no runtime dependency on the host's `glibc` or shared OpenSSL libraries.
- **Older CPU support:** compiled with `-march=x86-64 -mtune=generic` for the x86-64-v1 baseline.
- **Legacy package format:** `control.tar.gz` and `data.tar.xz`, compatible with older `dpkg` releases.
- **Hardening:** stack protection, stack-clash protection, initialized automatic stack variables, and `fortify-headers`.

### Server integration

The package supplies `ssh.service` (also available as `sshd.service`) and a SysV init script. It preserves `/etc/ssh`, does not replace host keys or `sshd_config`, and validates the server configuration before automatic start or restart. Review APT's proposed removals before installing: the package replaces the distribution's `openssh-client`, `openssh-server`, and `openssh-sftp-server` packages.

The package uses the Debian and Ubuntu SFTP layout. The executable is installed at `/usr/lib/openssh/sftp-server`, and `/usr/lib/sftp-server` is a relative symlink to it. An existing `Subsystem sftp` directive that uses either path can be kept as written.

For X11 forwarding, install the distribution's `xauth`. The package lists it under `Suggests` and uses `/usr/bin/xauth` by default. After replacing the distribution's OpenSSH, APT may offer to autoremove an automatically installed `xauth` and its unused libraries. If you use `ssh -X`, run `apt-mark manual xauth` to keep it. Server-side forwarding requires `X11Forwarding yes` in `sshd_config` and a client that requests it.

### DSA support and upgrades

This build supports DSA (`ssh-dss`) for fleets of older terminals and appliances. Many devices ship with a DSA host key baked into firmware. For devices that cannot be rekeyed, SSH access depends on clients continuing to accept that fixed key and its existing fingerprint.

Debian's Wheezy-era `openssh-blacklist` and `openssh-blacklist-extra` are data files for its weak-key checks. This build does not use them. If migrating an installation that still has old RSA or DSA keys, audit their provenance before replacement and rotate any keys generated with the affected Debian OpenSSL versions. [Debian's `ssh-vulnkey` manual](https://manpages.debian.org/wheezy/openssh-client/ssh-vulnkey.1.en.html)

Upgrading this package keeps the server's existing host key files and their fingerprints. A server with a valid DSA host key can keep using it, including when it is the only host key. Keep your existing `HostKey` entries. On systems that use the default paths, `sshd` also looks for `/etc/ssh/ssh_host_dsa_key`.

The client supports terminals that require `diffie-hellman-group1-sha1` with either `ssh-rsa` or `ssh-dss` straight after installation. These algorithms follow the upstream defaults in the client's lists, so modern algorithms remain available and preferred. Existing explicit algorithm lists in SSH config continue to apply.

Both client and server defaults include Group 1, RSA/SHA-1 and DSA. The server needs a matching RSA or DSA host key on disk to present it to an old client. DSA uses 1024-bit keys and SHA-1. DSA user keys require an explicit `PubkeyAcceptedAlgorithms` setting.

See the [annotated sshd_config example](examples/sshd-host-key-upgrade.conf) to add modern server keys alongside an existing DSA key, verify their fingerprints, and reload safely.

For a staged migration of server host keys and user login keys, see the [DSA key migration guide](docs/dsa-key-migration.md). It covers trust distribution, old clients that still use `id_dsa`, and how to verify each path before retiring a key.

GitHub Actions loads a DSA private key in legacy PEM format and checks connections with DSA, RSA, ECDSA, Ed25519, and ML-DSA/Ed25519 host keys. The client also connects with its built-in defaults to a server restricted to `diffie-hellman-group1-sha1` and either `ssh-rsa` or `ssh-dss`.

### PAM

The static build accepts and ignores legacy `UsePAM` and `PAMServiceName` directives. Hosts that rely on PAM for authentication, account checks, or session setup need a PAM-enabled build.

> [!NOTE]
> SSH session accounting is opt-in in this package. `Utmp`, `Wtmp`, and `RecordLastLog` all default to `no`; authentication logs remain separate.

The static server does not load the host's glibc NSS modules. If an account depends on LDAP or SSSD for its identity, check that access separately before replacing the distro server. Session accounting is controlled by three independent `sshd_config` directives. Set `Utmp yes` to expose active SSH terminal sessions to `who` and `w`; set `Wtmp yes` to record logins and logouts for `last`; set `RecordLastLog yes` to update the per-user last-login record in `/var/log/lastlog`. These settings control writes only; `PrintLastLog` separately controls whether sshd displays a previous-login message. The package serializes utmp, wtmp, and lastlog entries in the Linux x86-64 glibc file format. [Session accounting patch](patches/openssh/session-accounting.patch) · [Lastlog ABI patch](patches/openssh/lastlog-abi.patch)

Each local patch documents its purpose, origin, and project adaptation in its header. See the [OpenSSH patch notes](patches/openssh/README.md) for the complete inventory and review scope.

### Host-based authentication

`ssh-keysign` is installed as a regular executable. Normal SSH user key authentication, SCP and SFTP do not need it to run as root. If you already use `HostbasedAuthentication` and have addressed the applicable kernel security updates, opt in to the privileged helper with a persistent package permission override:

```sh
dpkg-statoverride --update --add root root 4755 /usr/lib/openssh/ssh-keysign
```

The client also needs `EnableSSHKeysign yes` in its system configuration. Check for an existing override with `dpkg-statoverride --list /usr/lib/openssh/ssh-keysign` before adding one. [ssh-keysign manual](https://manpages.debian.org/unstable/openssh-client/ssh-keysign.8.en.html) · [Kernel advisory](https://ubuntu.com/security/CVE-2026-46333)

## What we patched and why

### DSA and existing host keys

OpenSSH disabled DSA by default in 2015 and removed the implementation in 10.0. OpenSSH 8.8 disabled RSA signatures made with SHA-1 by default. Both decisions concern weak algorithms, but they leave an operator with different options. A disabled signature can be enabled in the config. A removed implementation has to be restored in the code before any config option can use it. [OpenSSH release notes](https://www.openssh.org/releasenotes.html)

The DSA patch restores key parsing, signing and verification in OpenSSH 10.7p1. That includes loading an existing DSA private key in PEM format. The patched client verifies DSA host signatures, the patched daemon can present its existing DSA key, and `ssh-keygen` and `ssh-keyscan` recognize the key type again. Servers using the default paths can load `/etc/ssh/ssh_host_dsa_key`. A server with a custom key path reads it from its existing `HostKey` directive. When the same private key loads after the upgrade, its public fingerprint is the one the runner already trusts. [DSA patch](patches/openssh/reenable-dsa-10.7.patch)

A server can present its existing DSA identity while users sign in with Ed25519 keys. The build adds `ssh-rsa` and `ssh-dss` after the upstream entries in the daemon's default `HostKeyAlgorithms` list. DSA user signatures still require an explicit `PubkeyAcceptedAlgorithms` setting. That distinction lets you keep the host fingerprint during the package upgrade without requiring a change to the login keys.

### Key exchange, host signatures and session ciphers

Two devices can both speak SSH 2 and still have no algorithm in common for a particular stage of the connection. Each setting below controls a separate part of the handshake or session. [OpenSSH legacy options](https://www.openssh.org/legacy.html)

| SSH setting | What it governs | What this package does |
|---|---|---|
| `KexAlgorithms` | How the peers establish fresh session keys | Both sides append `diffie-hellman-group1-sha1`, the old 1024-bit finite-field DH exchange. |
| `HostKeyAlgorithms` | How the server signs the exchange to prove its identity | Both sides append `ssh-rsa` and `ssh-dss`. The server offers each when it has a usable host key of the corresponding type. |
| `Ciphers` | How the session payload is encrypted in each direction | OpenSSH 10.7p1 defaults to ChaCha20-Poly1305, AES-GCM, and AES-CTR. CBC ciphers are outside the default list. |
| `MACs` | How packet integrity is checked when the negotiated cipher uses a separate MAC | The upstream MAC list is retained. AEAD ciphers such as AES-GCM and ChaCha20-Poly1305 provide authentication as part of the cipher. |
| `PubkeyAcceptedAlgorithms` | Which signatures are accepted when a user logs in with a key | The host key fallback leaves user authentication policy separate. DSA and RSA/SHA-1 login signatures require an explicit policy where needed. |

The defaults patch puts Group 1, RSA/SHA-1 and DSA after the upstream entries in their respective lists. A plain `ssh appliance` can use them when the peer has no newer options in common. A legacy client can also negotiate them with a default `sshd` from this package. The connecting client's offer determines the order of selection for these algorithms, so a client can select a legacy option that the server permits even when the server lists it last. Explicit lists in `ssh_config` or `sshd_config` continue to override the defaults. [Algorithm defaults patch](patches/openssh/legacy-algorithm-defaults.patch)

#### Migrate to post-quantum keys

OpenSSH 10.7p1 prefers the hybrid `ssh-mldsa44-ed25519` and `ssh-mldsa87-p384` signatures ahead of the classical ECDSA and Ed25519 signatures. The legacy host signature options stay at the tail. Host key selection still depends on what the client offers, including preferences from its `known_hosts`.

This build offers hybrid `mlkem768x25519-sha256` key exchange by default and supports hybrid `ssh-mldsa44-ed25519` signatures for server and user authentication. Key exchange protects session traffic when both peers negotiate it. Migrating authentication requires new keys. Add the hybrid host key alongside the classical identities clients already trust, verify the negotiated algorithms, and rotate user keys separately. Use explicit key types in provisioning, including `-b 384` when you intend to generate ECDSA P-384. [Post-quantum key migration guide](docs/pqc-migration.md)

#### Use modern algorithms for admin sessions

Keep Group 1, RSA/SHA-1 and DSA for the clients that need them. For routine administration, add an Ed25519 host key for broad compatibility and, for OpenSSH 10.6+ peers, the hybrid post-quantum `ssh-mldsa44-ed25519` host key. Distribute and verify their fingerprints while retaining the DSA key for equipment that still depends on it. Host-key signatures authenticate the server; hybrid `mlkem768x25519-sha256` key exchange protects session traffic and is already enabled by this build. See the [DSA key migration guide](docs/dsa-key-migration.md) for a staged rollout. If you want your own SSH client to refuse the legacy options for this server, put this in your client configuration.

```sshconfig
Host managed-server
    KexAlgorithms -diffie-hellman-group1-sha1
    HostKeyAlgorithms -ssh-rsa,ssh-dss
```

The same `sshd` can accept both kinds of connection. Older clients can keep using the management route they already have, whether that's a VPN or an isolated LAN. The server offers the enabled algorithms wherever it listens. Listener addresses and firewall rules determine which networks can reach it. A VPN can restrict reachability, and the SSH algorithms used inside it keep their own cryptographic properties.

The name `ssh-rsa` in a negotiation error means RSA **with SHA-1**. The same RSA key can make `rsa-sha2-256` or `rsa-sha2-512` signatures when both peers support them. An error naming `aes128-cbc` belongs to the cipher list and survives a successful fix to KEX or host signatures. If an appliance offers only that cipher, confirm that it is available with `ssh -Q cipher`, then add it just for that destination. [Upstream algorithm proposals](https://github.com/openssh/openssh-portable/blob/V_10_6_P2/myproposal.h) and [cipher implementations](https://github.com/openssh/openssh-portable/blob/V_10_6_P2/cipher.c)

```sshconfig
Host old-switch
    Ciphers +aes128-cbc
```

Use `ssh -Q kex`, `ssh -Q key-sig`, and `ssh -Q cipher` to see which algorithms the binary knows. Use `ssh -G appliance` to see what the client's configuration permits for a particular destination, and `ssh -vv -o ControlPath=none appliance` to see what a new connection negotiates. On the server, `sshd -T` prints the effective configuration. Pass `-C user=operator,host=terminal,addr=192.0.2.10` to see which settings apply after evaluating the relevant `Match` blocks.

### Configuration and service startup

Many distro configurations contain `UsePAM yes` and sometimes `PAMServiceName`. This package is built without PAM. The compatibility patch changes the parser's handling of those two options so it can read the existing config and leave PAM inactive. The fields remain in the config structures required by the server code. If your login depends on a PAM module for authentication, access rules, or session setup, you still need a PAM-enabled build. For deprecated directives such as `UsePrivilegeSeparation` and `RSAAuthentication`, the daemon can log a warning and continue. Check the exit status of `sshd -t`. [PAM compatibility patch](patches/openssh/legacy-profile.patch)

We build for the original x86-64 baseline and link musl, OpenSSL and zlib into the binaries so they can run without the host's shared copies of those libraries. The build checks that each binary is static and has a non-executable stack. The local `ssh -V` and `sshd -V` output keeps the upstream release as its first token, followed by this package's revision and build timestamp. A copied binary therefore still identifies both its OpenSSH release and its project build. The SSH network identification string remains the upstream `OpenSSH_10.6` form. The package includes `sshd`, `sshd-session` and `sshd-auth` at the paths used by OpenSSH 10.x, as well as the bundled SFTP server and other helpers. `sshd -V` only runs the listener binary. A real login also needs the session and authentication helpers to be in place. [Build script](scripts/build_static.py) · [Package contents](config.toml)

The package installs both a systemd unit and a SysV init script and ships `/var/empty` for privilege separation. During package configuration, `postinst` prepares the `sshd` account and `/run/sshd`, registers the service where the tools are available, and runs `sshd -t`. If the check passes, it asks the service manager to start or restart the daemon. If the check fails, it prints the reason and skips the service action. The systemd unit also checks the config on start. Its `KillMode=process` setting directs systemd to stop the listener process on a restart and leave the session processes alone. [Maintainer script](packaging/postinst) · [systemd unit](packaging/ssh.service) · [SysV init script](packaging/ssh.init)

If `/etc/ssh/sshd_config` is absent, the installer creates a default configuration and uses the packaged `ssh-keygen -A` to generate missing RSA, ECDSA, Ed25519, and hybrid ML-DSA-44/Ed25519 host keys. Existing DSA host keys remain usable for legacy clients. The default configuration uses public-key login. Add your public key to the target account's `authorized_keys` before connecting. On an existing server, the package uses the config and keys already on disk. A successful package install can still leave the service stopped, for example if local service policy declines the start. When upgrading over SSH, keep the current session open and make a second connection before signing out.

Schedule server upgrades in a maintenance window. Review APT's removal plan, make sure you have console or out-of-band access, and save the current package and a backup of `/etc/ssh` before upgrading. The public APT index lists one version. A configuration check can catch invalid options and keys. Verify a new login and an SFTP transfer to exercise the running server and its helpers.

### What we verified

- **GitHub Actions** unpacked the published package and exercised its own `sshd`, `sshd-session`, `sshd-auth`, and client. The test loaded a legacy PEM DSA private key, validated the config with the old PAM directives present, and opened authenticated connections using DSA, RSA/SHA-2, ECDSA, Ed25519, and ML-DSA/Ed25519 host keys. It then restricted the peer to Group 1 plus either `ssh-rsa` or `ssh-dss` and connected using the package's client defaults. With a modern peer, the test checked that the session negotiated modern algorithms. [Test script](scripts/check_host_keys.sh) · [Publishing run](https://github.com/amaxcz/openssh-legacy-backports/actions/runs/47160651599)
- **Server defaults** were tested with no `KexAlgorithms` or `HostKeyAlgorithms` entries in `sshd_config`. The modern client chose `mlkem768x25519-sha256` and Ed25519 and also logged in with the legacy options explicitly disabled. Clients limited to Group 1 plus either `ssh-rsa` or `ssh-dss` logged in to the same daemon. These cases test host key signatures. The test login itself uses an Ed25519 user key. [Server defaults run](https://github.com/amaxcz/openssh-legacy-backports/actions/runs/47211104243)

To check a deployment pipeline after upgrading, run the real job from its runner with the existing service account, trust file, transfer method and remote command. If the job reaches equipment through the updated server, include that connection as well. A new interactive login confirms the listener is reachable. The full job also exercises the file transfer, remote command and any downstream connection.

## Install from APT

The repository is signed with the shared RSA-4096 archive key. These commands verify the downloaded key's SHA-256 before installing it; APT then verifies the repository signature and package hashes.

### Debian 9+, Ubuntu 16.04+, and Linux Mint (HTTPS)

```bash
TEMP_KEYRING=$(mktemp) && \
curl -fsSL -o "$TEMP_KEYRING" \
  https://openssh-legacy-backports.dont-stop-me-now.com/key.gpg \
  && echo "f48f48984ec7baafb4ca0156c9fe9f9b800e7ede809ec72acb6d19d3e33ebd02  $TEMP_KEYRING" \
    | sha256sum -c - \
  && install -d -m 0755 /etc/apt/keyrings \
  && install -m 0644 "$TEMP_KEYRING" \
    /etc/apt/keyrings/dont-stop-me-now-archive-keyring.gpg \
  && echo "deb [signed-by=/etc/apt/keyrings/dont-stop-me-now-archive-keyring.gpg] https://openssh-legacy-backports.dont-stop-me-now.com legacy main" \
    > /etc/apt/sources.list.d/openssh-legacy-backports.list \
  && apt-get update \
  && apt-get install openssh-legacy-static
rm -f "$TEMP_KEYRING"
```

### Debian 7–8, Ubuntu 12.04–14.04, or an outdated CA store (HTTP)

```bash
TEMP_KEYRING=$(mktemp) && \
wget -qO "$TEMP_KEYRING" \
  http://openssh-legacy-backports.dont-stop-me-now.com/key.gpg \
  && echo "f48f48984ec7baafb4ca0156c9fe9f9b800e7ede809ec72acb6d19d3e33ebd02  $TEMP_KEYRING" \
    | sha256sum -c - \
  && install -m 0644 "$TEMP_KEYRING" \
    /etc/apt/trusted.gpg.d/dont-stop-me-now-archive-keyring.gpg \
  && echo "deb http://openssh-legacy-backports.dont-stop-me-now.com legacy main" \
    > /etc/apt/sources.list.d/openssh-legacy-backports.list \
  && apt-get update \
  && apt-get install openssh-legacy-static
rm -f "$TEMP_KEYRING"
```

On older APT releases without `signed-by=`, placing the key in `trusted.gpg.d` grants it global package-signing trust. The repository's `Release` file does not expire automatically.

## Automatic Updates (`unattended-upgrades`)

To allow `unattended-upgrades` to install updated OpenSSH Legacy Backports packages automatically, add `/etc/apt/apt.conf.d/55unattended-upgrades-openssh-legacy`:

```text
Unattended-Upgrade::Origins-Pattern {
    "origin=openssh-legacy-backports,archive=legacy";
};
```

This adds this repository to the allowed origins. `unattended-upgrades` must already be installed and scheduled on the machine.

### Verify the archive key

- **OpenPGP fingerprint:** `8DDA A69F DE6C 2B8A 76D1 EEBC 6C97 03C9 87E8 BE47`
- **SHA-256 (`key.gpg`):** `f48f48984ec7baafb4ca0156c9fe9f9b800e7ede809ec72acb6d19d3e33ebd02`

### Install a downloaded package

Download `openssh-legacy-static_*.deb` from the APT pool or from the [latest successful GitHub Actions build](https://github.com/amaxcz/openssh-legacy-backports/actions/workflows/build-openssh.yml):

```bash
dpkg -i openssh-legacy-static_*.deb
ssh -V
ldd /usr/bin/ssh || true
```

The package replaces the distribution's OpenSSH client and server packages. Back up `/etc/ssh` and inspect package-manager changes first. To remove it, run `dpkg -r openssh-legacy-static`, then reinstall the distribution packages you need.

## Build from source

Build in Ubuntu 26.04 LTS with the dependencies listed in [.github/workflows/build-openssh.yml](.github/workflows/build-openssh.yml):

```bash
python3 scripts/resolve_sources.py --use-apt --write
python3 scripts/build_static.py
python3 scripts/package_deb.py
```

The resolver reads GPG-authenticated Ubuntu APT source indexes and records exact package versions in `sources.lock`. The build verifies those versions, the upstream OpenSSH release signature and SHA-256, and the pinned `fortify-headers` archive. GitHub Actions builds the static executables and uploads the `.deb` as a workflow artifact.

Each build publishes `build-inputs.txt` alongside the package. It records the source commit, the lockfile and the SHA-256 digests of the local patches, including the conditional Alpine fallback. The upstream OpenSSH 10.7p1 source includes the workaround for CVE-2026-123158 and the follow-up hardening for portable password authentication. [Upstream release notes](https://www.openssh.org/txt/release-10.7)

Release builds attest the exact `.deb` and its build inputs. On a machine with GitHub CLI, verify the downloaded package provenance with `gh attestation verify ./openssh-legacy-static_*.deb --repo amaxcz/openssh-legacy-backports`.

## License

The packaging and repository tooling is licensed under the [MIT License](LICENSE). OpenSSH and bundled dependencies remain under their respective licenses.

More projects: https://dont-stop-me-now.com/
