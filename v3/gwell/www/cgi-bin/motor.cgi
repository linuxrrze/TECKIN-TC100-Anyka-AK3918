#!/bin/sh
# PTZ motor control. Bridges the web UI to /mnt/bin/akmotor, which issues the
# ioctl-only ABI of the ak39-motor driver on /dev/ak-motor0 (pan) and
# /dev/ak-motor1 (tilt). A shell CGI cannot ioctl, hence the helper.
#
#   GET                          -> availability probe (no state change):
#                                   {"ok":true,"available":0|1,"pan":0|1,"tilt":0|1}
#   POST axis=pan  action=left|right|stop  [steps] [speed]
#   POST axis=tilt action=up|down|stop     [steps] [speed]
# steps 1..4096 (default 64), speed 1..200 (optional). POSTs need the CSRF token.

. /mnt/www/cgi-bin/func.cgi

MOTOR_BIN="${MOTOR_BIN:-/mnt/bin/akmotor}"
DEV_PAN="${DEV_PAN:-/dev/ak-motor0}"
DEV_TILT="${DEV_TILT:-/dev/ak-motor1}"

# Return immediately instead of blocking for the whole move, so a web PTZ tap
# does not hold the HTTP request open for seconds. akmotor treats AKMOTOR_NOWAIT
# (any value) as fire-and-forget. This REQUIRES the fire-and-forget motor driver
# (ak_motor_release() no longer cancels an in-flight move on close); on a pre-fix
# kernel it would make nudges do nothing. If you must run this CGI on such a
# kernel, call it with AKMOTOR_NOWAIT=0 to force blocking (which keeps the fd
# open for the move's duration and so still works there).
case "${AKMOTOR_NOWAIT:-1}" in
  0|""|no|false) unset AKMOTOR_NOWAIT ;;
  *)             export AKMOTOR_NOWAIT=1 ;;
esac

# --- GET: is PTZ present? (no mutation, no CSRF) ---
if [ "${REQUEST_METHOD:-GET}" != "POST" ]; then
  printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n'
  _pan=0; _tilt=0
  [ -e "$DEV_PAN" ]  && _pan=1
  [ -e "$DEV_TILT" ] && _tilt=1
  _avail=0
  [ -x "$MOTOR_BIN" ] && [ "$_pan$_tilt" != "00" ] && _avail=1
  printf '{"ok":true,"available":%s,"pan":%s,"tilt":%s}\n' "$_avail" "$_pan" "$_tilt"
  exit 0
fi

# --- POST: a move/stop command (POST + CSRF enforced) ---
mutation_guard
rate_limit_check 100 10

printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n'

axis="${F_axis:-}"
action="${F_action:-}"
steps="${F_steps:-}"
speed="${F_speed:-}"

# axis/action must be a valid pair
case "$axis:$action" in
  pan:left|pan:right|pan:stop|tilt:up|tilt:down|tilt:stop) ;;
  *) printf '{"ok":false,"error":"invalid axis/action"}\n'; exit 0 ;;
esac

# steps: integer 1..4096, default 64
case "$steps" in ''|*[!0-9]*) steps=64 ;; esac
[ "$steps" -lt 1 ]    && steps=1
[ "$steps" -gt 4096 ] && steps=4096

# speed: optional integer 1..200
spargs=""
case "$speed" in
  ''|*[!0-9]*) ;;
  *) [ "$speed" -ge 1 ] && [ "$speed" -le 200 ] && spargs="$speed" ;;
esac

if [ ! -x "$MOTOR_BIN" ]; then
  printf '{"ok":false,"error":"motor helper not installed"}\n'; exit 0
fi

out="$("$MOTOR_BIN" "$axis" "$action" "$steps" $spargs 2>&1)"
rc=$?
audit_log_event motor "$axis/$action/$steps"

if [ "$rc" = "0" ]; then
  printf '{"ok":true,"axis":"%s","action":"%s","steps":%s}\n' "$axis" "$action" "$steps"
else
  esc="$(printf '%s' "$out" | sed 's/\\/\\\\/g; s/"/\\"/g' | tr -d '\r\n')"
  printf '{"ok":false,"error":"%s"}\n' "$esc"
fi
exit 0
