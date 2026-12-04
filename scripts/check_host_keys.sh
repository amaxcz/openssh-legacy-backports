#!/usr/bin/env bash
set -euo pipefail

test_dir=$(mktemp -d)
chmod 0755 "$test_dir"
pid=
cleanup() {
    status=$?
    if [[ -n "$pid" ]]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    if (( status != 0 )) && [[ -f "$test_dir/sshd.log" ]]; then
        cat "$test_dir/sshd.log" >&2
    fi
    rm -rf "$test_dir"
}
trap cleanup EXIT
trap 'status=$?; echo "check_host_keys.sh failed at line $LINENO (status $status)" >&2' ERR

dpkg-deb -x "$1" "$test_dir/pkg"
bin=$test_dir/pkg/usr/bin
sshd=$test_dir/pkg/usr/sbin/sshd
if [[ -u "$test_dir/pkg/usr/lib/openssh/ssh-keysign" ]]; then
    echo "ssh-keysign must be unprivileged by default" >&2
    exit 1
fi
install -d -m 0755 /var/empty /usr/lib/openssh
install -m 0755 "$test_dir"/pkg/usr/lib/openssh/sshd-{session,auth} /usr/lib/openssh/
getent passwd sshd >/dev/null || useradd -r -M -d /var/empty -s /bin/false sshd
useradd -m -p NP -s /bin/sh openssh-test

"$bin/ssh" -Q key-sig > "$test_dir/algorithms"
for algo in ssh-dss ssh-dss-cert-v01@openssh.com ssh-rsa ssh-ed25519 \
    ecdsa-sha2-nistp256 ecdsa-sha2-nistp384 ecdsa-sha2-nistp521 \
    sk-ssh-ed25519@openssh.com sk-ecdsa-sha2-nistp256@openssh.com \
    webauthn-sk-ecdsa-sha2-nistp256-cert-v01@openssh.com \
    ssh-mldsa44-ed25519 ssh-mldsa44-ed25519-cert \
    ssh-mldsa87-p384 ssh-mldsa87-p384-cert; do
    grep -Fx "$algo" "$test_dir/algorithms"
done

"$bin/ssh-keygen" -q -t dsa -m PEM -N '' -f "$test_dir/dsa"
grep -Fx -- '-----BEGIN DSA PRIVATE KEY-----' "$test_dir/dsa"
for type in rsa ecdsa ed25519 mldsa44-ed25519 mldsa87-p384; do
    "$bin/ssh-keygen" -q -t "$type" -N '' -f "$test_dir/$type"
done
"$bin/ssh-keygen" -q -t ed25519 -N '' -f "$test_dir/client"
cp "$test_dir/client.pub" "$test_dir/authorized_keys"

port=32222
cat > "$test_dir/sshd_config" <<EOF
ListenAddress 127.0.0.1
Port $port
PidFile $test_dir/sshd.pid
HostKey $test_dir/dsa
HostKey $test_dir/rsa
HostKey $test_dir/ecdsa
HostKey $test_dir/ed25519
HostKey $test_dir/mldsa44-ed25519
HostKey $test_dir/mldsa87-p384
AuthorizedKeysFile $test_dir/authorized_keys
PasswordAuthentication no
StrictModes no
UsePAM yes
PAMServiceName sshd
EOF
"$sshd" -t -f "$test_dir/sshd_config"
defaults=$("$sshd" -T -f "$test_dir/sshd_config")
host_key_order='^hostkeyalgorithms ssh-mldsa44-ed25519-cert,ssh-mldsa87-p384-cert,ecdsa-sha2-nistp384-cert-v01@openssh.com,.*ssh-mldsa44-ed25519,ssh-mldsa87-p384,ecdsa-sha2-nistp384,ecdsa-sha2-nistp521,ssh-ed25519,.*rsa-sha2-256,ssh-rsa,ssh-dss$'
kex_order='^kexalgorithms mlkem768x25519-sha256,.*,diffie-hellman-group1-sha1$'
grep -Ei "$kex_order" <<< "$defaults"
grep -Ei "$host_key_order" <<< "$defaults"
user_key_algorithms=$(grep -i '^pubkeyacceptedalgorithms ' <<< "$defaults")
grep -Ei '^pubkeyacceptedalgorithms ssh-mldsa44-ed25519-cert,ssh-mldsa87-p384-cert,ecdsa-sha2-nistp384-cert-v01@openssh.com,.*ssh-mldsa44-ed25519,ssh-mldsa87-p384,ecdsa-sha2-nistp384,ecdsa-sha2-nistp521,ssh-ed25519,' <<< "$user_key_algorithms"
if grep -Eq '([, ])ssh-(rsa|dss)(,|$)' <<< "$user_key_algorithms"; then
    echo "RSA/SHA-1 or DSA user signatures unexpectedly enabled by default" >&2
    exit 1
fi

"$bin/ssh" -G -F /dev/null 127.0.0.1 > "$test_dir/client_config"
grep -Ei "$kex_order" "$test_dir/client_config"
grep -Ei "$host_key_order" "$test_dir/client_config"

start_server() {
    "$sshd" -D -e -f "$test_dir/sshd_config" "$@" >> "$test_dir/sshd.log" 2>&1 &
    pid=$!
    for attempt in {1..30}; do
        kill -0 "$pid" || return 1
        if [[ -f "$test_dir/sshd.pid" ]]; then
            return 0
        fi
        sleep 0.1
    done
    echo "sshd did not become ready" >&2
    return 1
}

stop_server() {
    kill "$pid"
    wait "$pid" || true
    pid=
    rm -f "$test_dir/sshd.pid"
}

start_server

"$bin/ssh-keyscan" -T 5 -p "$port" -t dsa,rsa,ecdsa,ed25519,mldsa44-ed25519,mldsa87-p384 \
    127.0.0.1 > "$test_dir/scan"

check_login() {
    "$bin/ssh" -F /dev/null -p "$port" -i "$test_dir/client" \
        -o BatchMode=yes -o ConnectTimeout=5 -o IdentitiesOnly=yes \
        -o "UserKnownHostsFile=$test_dir/scan" \
        -o StrictHostKeyChecking=yes "$@" openssh-test@127.0.0.1 \
        'echo SSH login OK'
}

for type in dsa rsa ecdsa ed25519 mldsa44-ed25519 mldsa87-p384; do
    read -r algo key _ < "$test_dir/$type.pub"
    grep -Fx "[127.0.0.1]:$port $algo $key" "$test_dir/scan"
    if [[ "$algo" == ssh-rsa ]]; then
        algo=rsa-sha2-512
    fi
    echo "Checking $algo"
    check_login -o "HostKeyAlgorithms=$algo"
done

check_login -v 2>"$test_dir/modern.log"
grep -F 'kex: algorithm: mlkem768x25519-sha256' "$test_dir/modern.log"
grep -F 'kex: host key algorithm: ssh-mldsa44-ed25519' "$test_dir/modern.log"

echo "Checking login with legacy algorithms disabled on the client"
check_login -o KexAlgorithms=-diffie-hellman-group1-sha1 \
    -o HostKeyAlgorithms=-ssh-rsa,ssh-dss

for algo in ssh-rsa ssh-dss; do
    echo "Checking server defaults against a client offering only group1 and $algo"
    check_login -o KexAlgorithms=diffie-hellman-group1-sha1 -o "HostKeyAlgorithms=$algo"
done
stop_server

for algo in ssh-rsa ssh-dss; do
    echo "Checking client defaults against a server offering only group1 and $algo"
    start_server -o KexAlgorithms=diffie-hellman-group1-sha1 -o "HostKeyAlgorithms=$algo"
    check_login -v 2>"$test_dir/$algo.log"
    grep -F 'kex: algorithm: diffie-hellman-group1-sha1' "$test_dir/$algo.log"
    grep -F "kex: host key algorithm: $algo" "$test_dir/$algo.log"
    stop_server
done

command -v who >/dev/null || {
    echo "Required glibc accounting reader is missing: who" >&2
    exit 1
}
cc -std=c11 -O2 -Wall -Wextra -Werror \
    "$(dirname "$0")/check_accounting_abi.c" -o "$test_dir/check-accounting-abi"
accounting_reader=$test_dir/check-accounting-abi
install -d -m 0755 /var/log
touch /var/log/wtmp /var/log/lastlog
chmod 0644 /var/log/wtmp /var/log/lastlog

echo "Checking session accounting defaults (all disabled)"
wtmp_size=$(stat -c %s /var/log/wtmp)
lastlog_size=$(stat -c %s /var/log/lastlog)
start_server
check_login >/dev/null
if who | grep -q '^openssh-test[[:space:]]'; then
    echo "Utmp recorded a session with its default disabled" >&2
    exit 1
fi
if "$accounting_reader" wtmp openssh-test; then
    echo "Wtmp recorded a session with its default disabled" >&2
    exit 1
else
    reader_status=$?
    [[ $reader_status == 1 ]] || exit "$reader_status"
fi
if "$accounting_reader" lastlog "$(id -u openssh-test)"; then
    echo "Lastlog recorded a session with its default disabled" >&2
    exit 1
else
    reader_status=$?
    [[ $reader_status == 1 ]] || exit "$reader_status"
fi
[[ $(stat -c %s /var/log/wtmp) == "$wtmp_size" ]]
[[ $(stat -c %s /var/log/lastlog) == "$lastlog_size" ]]

stop_server
cat >> "$test_dir/sshd_config" <<'EOF'
Utmp yes
Wtmp yes
RecordLastLog yes
PrintLastLog yes
EOF
"$sshd" -t -f "$test_dir/sshd_config"
enabled=$("$sshd" -T -f "$test_dir/sshd_config")
grep -Eiq '^utmp yes$' <<< "$enabled"
grep -Eiq '^wtmp yes$' <<< "$enabled"
grep -Eiq '^recordlastlog yes$' <<< "$enabled"
grep -Eiq '^printlastlog yes$' <<< "$enabled"
start_server

echo "Checking enabled utmp/wtmp/lastlog records with glibc tools"
"$bin/ssh" -vvv -F /dev/null -p "$port" -i "$test_dir/client" \
    -o BatchMode=yes -o ConnectTimeout=5 -o IdentitiesOnly=yes \
    -o RequestTTY=force \
    -o "UserKnownHostsFile=$test_dir/scan" \
    -o StrictHostKeyChecking=yes -tt openssh-test@127.0.0.1 \
    'sleep 10' >"$test_dir/accounting-session.log" 2>&1 &
session_pid=$!
seen_utmp=no
for attempt in {1..50}; do
    if who | grep -q '^openssh-test[[:space:]]'; then
        seen_utmp=yes
        break
    fi
    kill -0 "$session_pid" 2>/dev/null || break
    sleep 0.1
done
if [[ "$seen_utmp" != yes ]]; then
    if ! "$accounting_reader" utmp openssh-test; then
        cat "$test_dir/accounting-session.log" >&2
        ls -l /var/run/utmp /var/log/wtmp /var/log/lastlog >&2 || true
        od -Ax -tx1z -N 384 /var/run/utmp >&2 || true
        "$accounting_reader" wtmp openssh-test || true
        "$accounting_reader" lastlog "$(id -u openssh-test)" || true
        echo "Utmp yes did not write a glibc-format SSH PTY record" >&2
        exit 1
    fi
    echo "glibc ABI reader found the utmp record; coreutils who did not display it"
fi
wait "$session_pid"
if ! "$accounting_reader" wtmp openssh-test; then
    echo "Wtmp yes did not record a glibc-format SSH session" >&2
    exit 1
fi
if ! "$accounting_reader" lastlog "$(id -u openssh-test)"; then
    echo "RecordLastLog yes did not update the user's lastlog entry" >&2
    exit 1
fi
printf 'exit\n' | "$bin/ssh" -F /dev/null -p "$port" -i "$test_dir/client" \
    -o BatchMode=yes -o ConnectTimeout=5 -o IdentitiesOnly=yes \
    -o "UserKnownHostsFile=$test_dir/scan" \
    -o StrictHostKeyChecking=yes -tt openssh-test@127.0.0.1 \
    >"$test_dir/print-lastlog.log" 2>&1
if ! grep -q '^Last login:' "$test_dir/print-lastlog.log"; then
    cat "$test_dir/print-lastlog.log" >&2
    echo "PrintLastLog did not read the glibc-format lastlog entry" >&2
    exit 1
fi
stop_server
