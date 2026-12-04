# Migrating legacy DSA SSH keys

This guide describes a staged migration from DSA keys. It does not convert a DSA key into another key type: host keys and user keys have to be replaced at the systems that use them. Keep the existing DSA keys available while you establish and test their replacements.

Installing `openssh-legacy-static` does not rotate host keys. The package restores DSA support so existing identities can keep working while the administrator plans a separate migration.

## Two different uses of DSA

An SSH server's **host key** identifies the server during key exchange. A user's **login key** authenticates an account after the connection is established. They are negotiated and configured separately.

This build includes `ssh-dss` in the server's default `HostKeyAlgorithms` after upstream algorithms. A client that supports only DSA can therefore continue to verify the existing DSA host key without a `HostKeyAlgorithms +ssh-dss` override. A modern client can use a modern host key when it trusts that key.

DSA user-key signatures are different. They are not enabled in the default `PubkeyAcceptedAlgorithms` policy. Older clients that still support DSA may offer their default `id_dsa` identity automatically, but the server must explicitly allow the signature while that login remains in use. Modern OpenSSH clients also require an explicit client-side setting to use a DSA login key.

## 1. Add modern server host keys

For a full rollout covering classical and hybrid keys, see the [post-quantum key migration guide](pqc-migration.md).

Keep the current DSA host key in place. For broad compatibility, add an Ed25519 host key; for post-quantum-capable peers, also add OpenSSH 10.6's hybrid `ssh-mldsa44-ed25519` host key. OpenSSH describes this as a hybrid post-quantum signature combining ML-DSA-44 with Ed25519. Neither new key replaces or regenerates the existing DSA identity. See the [OpenSSH 10.6 release notes](https://www.openssh.org/txt/release-10.6).

```sh
ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/ssh_host_ed25519_key
ssh-keygen -q -t mldsa44-ed25519 -N '' -f /etc/ssh/ssh_host_mldsa44_ed25519_key
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
ssh-keygen -lf /etc/ssh/ssh_host_mldsa44_ed25519_key.pub
```

Record both fingerprints and distribute the public keys to clients' `known_hosts` files through a trusted channel. Verify each fingerprint independently before trusting the new key. Do not treat an unverified `ssh-keyscan` result as proof of identity. Ed25519 is supported by a much wider range of deployed clients; the hybrid key requires a recent OpenSSH client, including OpenSSH 10.6.

Some OpenSSH clients prefer host-key types they already know for that host. If `known_hosts` contains only the DSA key, a modern client may keep selecting DSA even after the server offers newer keys. Add and verify both new host keys first, alongside the existing DSA entry; then check the negotiated key from the actual client or CI runner. This preference is implemented in [OpenSSH's host-key selection code](https://github.com/openssh/openssh-portable/blob/V_10_6_P2/sshconnect2.c).

If the configuration already has `HostKey` directives, keep them and add the new paths alongside them. If `sshd` currently uses the default paths, the first explicit `HostKey` directive replaces that default list, so explicitly retain existing keys that clients rely on, such as `/etc/ssh/ssh_host_rsa_key` or `/etc/ssh/ssh_host_ecdsa_key`. The following example shows the two new keys alongside DSA:

```text
HostKey /etc/ssh/ssh_host_ed25519_key
HostKey /etc/ssh/ssh_host_mldsa44_ed25519_key
HostKey /etc/ssh/ssh_host_dsa_key
```

Key exchange establishes the session keys that protect traffic. When both peers negotiate `mlkem768x25519-sha256`, which this build enables by default, the hybrid exchange protects recorded traffic against future quantum decryption. That protection also applies when the server authenticates with an Ed25519 host key. The hybrid `ssh-mldsa44-ed25519` host key adds post-quantum protection to server authentication for clients that negotiate it.

This is a forward-looking migration, not a claim that RSA-2048 or Ed25519 has been practically broken today. A sufficiently capable quantum computer would threaten widely used RSA and elliptic-curve public-key systems. NIST standardizes ML-DSA for digital signatures and describes it as designed to remain secure against large-scale quantum computers ([FIPS 204](https://csrc.nist.gov/pubs/fips/204/final)). OpenSSH's hybrid signature retains the classical Ed25519 component alongside ML-DSA during the transition.

Validate and reload the service using the service manager available on the host:

```sh
/usr/sbin/sshd -t && systemctl reload ssh.service
```

On a SysV system, use `service ssh reload` after the same configuration check. Keep the current SSH session open, then test a second connection from a modern client and from each legacy client that must remain supported. OpenSSH 10.6-or-newer clients can negotiate `ssh-mldsa44-ed25519`; older clients can use Ed25519, and DSA-only equipment can continue using the retained DSA key. Client debug output (`ssh -vv`) reports the negotiated host-key algorithm.

## 2. Rotate user and service login keys separately

Generate a replacement key on the actual client, CI runner, or automation host. Where both ends support it, OpenSSH's `mldsa44-ed25519` hybrid key is available for user authentication too. Ed25519 remains the broadly compatible choice for clients that do not support the hybrid signature. Check the real client before choosing the replacement type.

Add the new public key to the account's `authorized_keys` **without removing the old DSA entry**. Force a test with the new identity from the real job or service account:

```sh
ssh -i ~/.ssh/id_ed25519 -o IdentitiesOnly=yes user@server
```

For a legacy client that must continue authenticating with `id_dsa`, temporarily allow DSA signatures on the server, scoped to the affected account where practical:

```text
Match User legacy-account
    PubkeyAcceptedAlgorithms +ssh-dss
```

An older client that supports DSA can send its DSA signature without knowing this option; the server-side exception is what allows it. A modern OpenSSH client using a DSA login key must also opt in on the client, for example in a matching `Host` block:

```sshconfig
Host legacy-server
    PubkeyAcceptedAlgorithms +ssh-dss
```

Keep this exception only as long as an identified client needs it. Remove the DSA `authorized_keys` entry only after the replacement key has succeeded in every relevant interactive, scheduled, and CI job.

## 3. Check what still depends on DSA

For user-key authentication, a temporary `LogLevel VERBOSE` can record accepted public-key types and fingerprints in the host's authentication log. Check the system's actual log destination, such as `/var/log/auth.log` or the SSH service journal. Restore the previous log level after the audit.

Those authentication logs do not reliably tell you which **server host key** each client negotiated. Check that from client-side `ssh -vv` output during real connections, or from the client/runner's own connection logs. Do not infer host-key usage from `Accepted publickey` entries: those describe user authentication, not the server's identity key.

## 4. Retire DSA only after the replacements work

Once the new fingerprints are trusted by the clients that support them, the Ed25519 key covers older non-DSA clients, the remaining legacy clients have a deliberate supported path, and the real jobs succeed, remove the DSA host key from the active `HostKey` list and disable its negotiation on the server:

```text
HostKeyAlgorithms -ssh-dss
```

Separately remove any temporary `PubkeyAcceptedAlgorithms +ssh-dss` exception after no user or service account needs DSA login signatures. Validate with `sshd -t`, reload, and repeat the real connection checks. Keep a protected rollback copy of the old host key until the migration is complete and recovery no longer depends on it.

There is no requirement to retire DSA on a fixed date. If a device still depends on its existing key and the administrator chooses to keep that path, this package can preserve it while the rest of the fleet moves on.
