# OpenSSH patch notes

These patches are applied to the signed portable OpenSSH 10.6p2 release in the order listed by `scripts/build_static.py`. They are kept as separate, reviewable changes so their purpose and origin remain visible when the upstream source is refreshed.

Each patch uses DEP-3 metadata to state what it changes and where the change comes from. Upstream code keeps its original copyright and source attribution. Local patches are identified as project-local adaptations; no upstream authorship is implied for them.

## Patch inventory

| Patch | Purpose and behavior | Origin and adaptation |
|---|---|---|
| [`build-id.patch`](build-id.patch) | Makes `ssh -V`, `sshd -V`, `sshd-session -V`, and `sshd-auth -V` report the upstream release followed by this package's vendor revision and build timestamp. This lets a copied binary identify its OpenSSH release and project build. The SSH protocol identification string remains upstream's `OpenSSH_10.6` form. | Local change to OpenSSH's version-reporting paths; `SSH_BUILD_VERSION` is supplied by the build. |
| [`session-accounting.patch`](session-accounting.patch) | Adds the `Utmp` and `Wtmp` server options, both defaulting to `no`, and gates session accounting writes on those options. It serializes Linux x86-64 glibc `utmp` records (384 bytes), supports reads needed for `last`/previous-login display, and uses locking and rollback for direct file updates. This is a musl-to-glibc file-format compatibility layer; it does not change authentication or access-control decisions. | Local adaptation of OpenSSH `loginrec.c` accounting paths. The record layout is explicitly encoded and size-checked; it is not copied from a third-party patch set. |
| [`lastlog-abi.patch`](lastlog-abi.patch) | Adds `RecordLastLog`, default `no`, and reads/writes the 292-byte Linux x86-64 glibc `lastlog` record at the glibc UID-based offset. `PrintLastLog` remains a separate display setting. | Local ABI adapter for the glibc on-disk format when OpenSSH is built against musl. |
| [`reenable-dsa-10.6.patch`](reenable-dsa-10.6.patch) | Restores DSA key parsing, signing and verification in OpenSSH 10.6p2, including legacy PEM private keys, so existing DSA host keys can remain usable. It does not re-enable DSA user authentication by default. | Port to 10.6p2 of OpenSSH portable's DSA implementation, which retains the embedded OpenBSD source revision and Markus Friedl copyright notices. Integration changes are local. |
| [`legacy-algorithm-defaults.patch`](legacy-algorithm-defaults.patch) | Appends `diffie-hellman-group1-sha1`, `ssh-rsa` and (when compiled with DSA) `ssh-dss` to the relevant default negotiation lists. The defaults retain upstream algorithms and their priority in the configured lists; explicit administrator configuration still governs. | Local policy patch against upstream `myproposal.h`; no third-party patch bundle. |
| [`legacy-profile.patch`](legacy-profile.patch) | When built without PAM, recognizes `UsePAM` and `PAMServiceName` in existing configurations, logs `Ignored option ...`, and continues with PAM inactive. It does not provide PAM authentication or session modules. | Local compatibility patch against upstream `servconf.c`; no third-party patch bundle. |
| [`prefer-hybrid-signatures.patch`](prefer-hybrid-signatures.patch) | Prefers ML-DSA-44/Ed25519, then ECDSA P-384 and Ed25519 among plain keys, with the corresponding certificate types reordered. | Backports the final `myproposal.h` order from upstream commits `0b47a8f` and `310181f`. |

When updating the OpenSSH source pin, check the new release's signature lists. If it already includes this preference order, mark `prefer-hybrid-signatures.patch` obsolete in this inventory and remove it from the build's patch list. A failed patch application also warrants checking for context changes.

## Review boundaries

The accounting patches are the highest-risk local changes because they write privileged session records in a binary format consumed by system tools. Their compatibility target is Linux x86-64 with the glibc file ABI. Compile-time size checks prevent silently using the encoded formats with a different layout. The `Utmp`, `Wtmp`, and `RecordLastLog` options default to `no`; enabling each one is an explicit administrator choice. The test suite checks parsing, defaults, disabled writes, enabled writes, and the behavior of standard readers in the build environment. That coverage is evidence of tested behavior, not a proof that every target system has been exercised.

The DSA and legacy algorithm changes deliberately restore negotiation options for old peers. Their presence does not make them suitable for every connection. Operators can remove legacy algorithms in client or server configuration, and the client and server user-authentication policies remain distinct from host-key negotiation.
