# Migrate SSH authentication to post-quantum keys

Rotate SSH keys in stages, as you would when retiring DSA. Keep the keys that clients and automation already trust. Add a hybrid host key, distribute its public key, and verify fresh connections before removing any older identity. Installing the package preserves existing keys.

## What changes in each connection

| SSH layer | Algorithm in this build | Migration |
| --- | --- | --- |
| Session key exchange | `mlkem768x25519-sha256` (ML-KEM-768 and X25519) | Already in the defaults. Both peers must negotiate a hybrid exchange to protect recorded traffic against future quantum decryption. |
| Server authentication | `ssh-mldsa44-ed25519` (ML-DSA-44 and Ed25519) | Generate a new host key and distribute the verified public key to compatible clients. |
| User authentication | `ssh-mldsa44-ed25519` | Generate a separate login key and add its public half to the account's authorized keys. |

An SSH session can use hybrid key exchange with a classical host key. Ed25519 and ECDSA P-384 are classical signatures. They remain useful for compatibility while the fleet moves to hybrid authentication. See the [OpenSSH explanation of post-quantum SSH](https://www.openssh.org/pq.html).

## Generate keys with an explicit type

OpenSSH 10.6p2 generates Ed25519 when `ssh-keygen` runs without a type. OpenSSH 10.7p1 changes that default to ECDSA P-384. Specify the type and, for ECDSA, the curve size in scripts and provisioning. These examples create distinct user identities. Check the target paths before generating keys and keep the existing private files.

```sh
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519
ssh-keygen -t ecdsa -b 384 -f ~/.ssh/id_ecdsa_p384
ssh-keygen -t mldsa44-ed25519 -f ~/.ssh/id_mldsa44_ed25519
```

OpenSSH 10.6 uses the algorithm name without the experimental `@openssh.com` suffix. Generate a fresh hybrid key if you previously used that experimental format. [OpenSSH 10.6 release notes](https://www.openssh.org/txt/release-10.6)

OpenSSH 10.7 adds `ssh-mldsa87-p384` as a second hybrid signature. Use `ssh-keygen -t mldsa87-p384` when both peers support it. Keep the ML-DSA-44/Ed25519 identity available for peers that support the OpenSSH 10.6 format. [OpenSSH 10.7 release notes](https://www.openssh.org/txt/release-10.7)

## Add the server host key

Check that `ssh -Q key-sig` lists `ssh-mldsa44-ed25519` on the clients you plan to migrate. On the server, generate the hybrid key if the path is unused and record its fingerprint.

```sh
sudo ssh-keygen -t mldsa44-ed25519 -f /etc/ssh/ssh_host_mldsa44_ed25519_key -N ''
ssh-keygen -lf /etc/ssh/ssh_host_mldsa44_ed25519_key.pub
```

For comparison, these commands generate classical host keys at the standard paths. Use them only when adding a missing identity that your clients need.

```sh
sudo ssh-keygen -t ed25519 -f /etc/ssh/ssh_host_ed25519_key -N ''
sudo ssh-keygen -t ecdsa -b 384 -f /etc/ssh/ssh_host_ecdsa_key -N ''
```

If the server uses the default host key paths, the hybrid path above is included in OpenSSH 10.6 and later. If the effective sshd configuration has explicit `HostKey` entries, add the following line alongside them. The first explicit entry replaces the implicit list, so retain every existing key that clients rely on, including DSA for equipment that still needs it.

```text
HostKey /etc/ssh/ssh_host_mldsa44_ed25519_key
```

Distribute the verified public key to the `known_hosts` entries used by compatible clients and CI runners. Keep their existing entries during rollout. Keep `ssh-mldsa44-ed25519` entries out of shared `known_hosts` files used by OpenSSH tools older than 10.6 that lack support for that key type. Those tools can reject the file when rewriting it with `ssh-keygen -H` or `-R`. Use a separate trust file for compatible tools, and test any database or provisioning field that stores public keys before updating a fleet.

Keep the current session open. Validate and reload the service, then open a fresh connection from each client class.

```sh
sudo /usr/sbin/sshd -t && sudo systemctl reload ssh.service
```

On SysV systems use `sudo service ssh reload` after the same configuration check.

## Verify the negotiated algorithms and rotate login keys

For a compatible client with the new host key already trusted, explicitly test both algorithms with a fresh connection.

```sh
ssh -vv -o ControlPath=none -o StrictHostKeyChecking=yes \
    -o KexAlgorithms=mlkem768x25519-sha256 \
    -o HostKeyAlgorithms=ssh-mldsa44-ed25519 user@server true
```

Look for `kex: algorithm: mlkem768x25519-sha256` and `kex: host key algorithm: ssh-mldsa44-ed25519`. Also test the connection without algorithm overrides. Client preferences and existing `known_hosts` entries can favor a classical key even when both sides support the hybrid. The order of `HostKey` lines does not control negotiation.

For user authentication, add the new hybrid public key alongside the existing authorized key. Preserve any account restrictions attached to the old entry, such as a forced command for backups. Test the actual login or job using `-o IdentitiesOnly=yes -i ~/.ssh/id_mldsa44_ed25519`. Check the verbose output for acceptance of that public key and successful authentication.

Retire classical host and user keys only after the actual clients, runners, and scheduled jobs succeed on their replacement paths. Audit host key selection from client output. Server `Accepted publickey` entries describe user authentication. For appliances that still depend on DSA, see the [DSA key migration guide](dsa-key-migration.md).
