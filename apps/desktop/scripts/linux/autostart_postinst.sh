#!/bin/bash
# dpkg supplies the previous version for upgrades. User startup entries must
# be written as their owners, including when apt runs without a desktop login.
# An instance that was running before the upgrade still maps the previous
# binary, so it is replaced here: installing the package must leave the new
# build running instead of requiring a reboot or a manual restart.
[ "${1:-}" = configure ] || exit 0
set -u

LAUNCHER=/usr/bin/crossdesk
BINARY=/usr/lib/crossdesk/crossdesk-bin

# Prints the identifiers of every CrossDesk process owned by the account.
running_pids() {
    local uid="$1" process status owner executable
    for process in /proc/[0-9]*; do
        status="$process/status"
        [ -r "$status" ] || continue
        owner="$(sed -n 's/^Uid:[[:space:]]*\([0-9]*\).*/\1/p' "$status" 2>/dev/null)"
        [ "$owner" = "$uid" ] || continue
        executable="$(readlink "$process/exe" 2>/dev/null)" || continue
        case "$executable" in
            "$BINARY"|"$BINARY (deleted)") printf '%s\n' "${process#/proc/}" ;;
        esac
    done
}

# The launcher and the application map the same binary, so the environment of
# a running instance is the most faithful restart environment. WAYLAND_SOCKET
# carries an inherited descriptor that does not survive its process.
read_environment() {
    local pid="$1" entry
    ENVIRONMENT=()
    while IFS= read -r -d '' entry; do
        case "$entry" in
            PWD=*|OLDPWD=*|SHLVL=*|_=*|WAYLAND_SOCKET=*|CROSSDESK_HEADLESS_ACTIVE=*) continue ;;
        esac
        ENVIRONMENT+=("$entry")
    done < "/proc/$pid/environ"
}

# A headless supervisor or its --child cannot be restarted blindly because the
# display options belong to the command line that started it.
is_plain_launch() {
    local pid="$1" argument
    while IFS= read -r -d '' argument; do
        case "$argument" in
            --headless|--headless-*|--child) return 1 ;;
        esac
    done < "/proc/$pid/cmdline"
    return 0
}

while IFS=: read -r account _ uid _ _ user_dir _; do
    [ "$uid" -gt 0 ] && [ -n "$user_dir" ] || continue
    [ -f "$user_dir/.cache/CrossDesk/config.ini" ] ||
        [ -f "$user_dir/.config/autostart/CrossDesk.desktop" ] ||
        [ -d "/run/user/$uid" ] || continue

    mapfile -t pids < <(running_pids "$uid")
    restart=0
    # Only an instance that can be started again is replaced. A headless
    # supervisor carries its display options on the command line, so stopping
    # it here would end a session that cannot be recreated.
    if [ "${#pids[@]}" -gt 0 ] && ! is_plain_launch "${pids[0]}"; then
        echo "CrossDesk for $account runs with headless options; stop and start it again to use the new build." >&2
        pids=()
    fi
    if [ "${#pids[@]}" -gt 0 ] && ! read_environment "${pids[0]}"; then
        echo "Cannot read the CrossDesk environment of $account; restart it manually to use the new build." >&2
        pids=()
    fi
    if [ "${#pids[@]}" -gt 0 ]; then
        restart=1
        kill -TERM "${pids[@]}" 2>/dev/null || true
        for _ in $(seq 50); do
            alive=0
            for pid in "${pids[@]}"; do
                kill -0 "$pid" 2>/dev/null && alive=1
            done
            [ "$alive" -eq 0 ] && break
            sleep 0.1
        done
        # The tray indicator and the portal session are released by the normal
        # exit above; a stuck process is killed so the lock is never inherited.
        kill -KILL "${pids[@]}" 2>/dev/null || true
    fi

    /usr/sbin/runuser -u "$account" -- /usr/bin/env -i HOME="$user_dir" PATH=/usr/bin:/bin \
        "$LAUNCHER" --autostart-migrate </dev/null ||
        echo "CrossDesk will retry startup migration on the next launch for $account." >&2

    if [ "$restart" -eq 1 ]; then
        # Detach from the dpkg pipe: the package manager must not wait for the
        # desktop application to exit.
        setsid /usr/sbin/runuser -u "$account" -- /usr/bin/env -i "${ENVIRONMENT[@]}" \
            "$LAUNCHER" </dev/null >/dev/null 2>&1 &
        echo "CrossDesk restarted for $account with the new build." >&2
    fi
done < /etc/passwd
exit 0
