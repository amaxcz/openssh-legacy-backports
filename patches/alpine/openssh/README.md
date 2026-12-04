`pw.patch` is Alpine's musl/no-PAM password authentication fix. It is the same fix as OpenSSH 10.6p2's upstream commit. The builder applies it only when the selected upstream source does not already contain `MIN_PASSWORD_HASH_LEN`.

Source: [Alpine aports main/openssh](https://github.com/alpinelinux/aports/commit/f9f17dad4aacb27ff1c72990793e086cacfe9b66), upstream [OpenSSH fix](https://github.com/openssh/openssh-portable/commit/4353fdc43ef646c43a8dda7025cc1a898caf1482).
