#!/bin/bash
# Install, run and remove the service on this machine, against a Telegram server of its own.
# For CI and throwaway machines: sudo tests/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."

C=/etc/server-status
TOKEN=123456:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
work=$(mktemp -d)
chmod 755 "$work"

fail() {
	echo "FAIL: $*" >&2
	journalctl -u server-status --no-pager -n 30 >&2 || true
	exit 1
}
is() { [ "$2" = "$3" ] || fail "$1: expected '$3', got '$2'"; }
state() { systemctl "$1" server-status."$2" 2>/dev/null || true; }

for path in "$C" /etc/server-status.env /usr/local/bin/server-status; do
	[ ! -e "$path" ] || fail "$path exists, this is no throwaway machine"
done

cat >"$work/telegram.py" <<'EOF'
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        good = self.path.startswith(f"/bot{sys.argv[2]}/")
        with open(sys.argv[1], "a") as log:
            print(self.path.rsplit("/", 1)[1], body, file=log)
        answer = {"ok": good, "result": {"message_id": 1}, "description": "Unauthorized"}
        self.send_response(200 if good else 401)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())
    def log_message(self, *_):
        pass
HTTPServer(("127.0.0.1", 8099), Handler).serve_forever()
EOF
python3 "$work/telegram.py" "$work/calls" $TOKEN &
trap 'kill $!; rm -rf "$work"' EXIT

echo "== a first installation stops and asks for the token and the chat"
./install && fail "it must not succeed yet"
is "timer" "$(state is-enabled timer)" disabled
is "token" "$(stat -c '%U %a' $C/token)" "root 600"

echo "== version 0 is taken over"
./uninstall --purge
printf 'TOKEN="%s"\nCHAT_ID="-1005"\n' $TOKEN >/etc/server-status.env
touch /usr/local/bin/serverstatus
./install || true # the token is not a real one
is "token" "$(cat $C/token)" $TOKEN
is "token" "$(stat -c '%U %a' $C/token)" "root 600"
is "old file" "$(stat -c '%U %a' $C/server-status.env.old)" "root 600"
grep -qx 'chat_id = -1005' $C/config.toml || fail "the chat was not taken over"
[ ! -e /etc/server-status.env ] || fail "the old configuration is still there"
[ ! -e /usr/local/bin/serverstatus ] || fail "the old program is still there"

echo "== with a server that answers it is installed and runs"
sed -i 's|^# api_url = .*|api_url = "http://127.0.0.1:8099"|' $C/config.toml
./install
is "timer" "$(state is-enabled timer) $(state is-active timer)" "enabled active"
systemctl start server-status || fail "the service failed"
grep -q '^sendMessage .*"chat_id": -1005.*MiB\|^sendMessage .*"chat_id": -1005.*GiB' "$work/calls" ||
	fail "no status was sent"
systemctl start server-status
grep -q '^editMessageText .*"message_id": 1' "$work/calls" || fail "the message was not updated"

echo "== a wrong token fails, and is not in the log"
echo 999:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb >$C/token
systemctl start server-status && fail "it must fail"
is "exit code" "$(systemctl show -P ExecMainStatus server-status)" 2
log=$(journalctl -u server-status --no-pager)
grep -q 'the bot token is wrong' <<<"$log" || fail "no reason in the log"
grep -qE 'a{30}|b{30}' <<<"$log" && fail "a token is in the log"

echo "== it can be removed"
./uninstall
[ -e $C/config.toml ] || fail "the configuration is gone"
./uninstall --purge
for path in $C /usr/local/bin/server-status /etc/systemd/system/server-status.{service,timer} /var/lib/private/server-status; do
	[ ! -e "$path" ] || fail "$path is still there"
done
echo "PASS"
