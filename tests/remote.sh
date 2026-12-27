#!/bin/sh
# Local-only check of TLS, authentication and isolation with a private test key.
set -eu
cd "$(dirname "$0")/.."
unshare -n sh -eu <<'LAB'
ip link set lo up
ip link add tailscale0 type veth peer name peer
ip addr add 100.88.10.1/24 dev tailscale0
ip link set tailscale0 up
unshare -n sleep 80 &
client=$!
server=''
temp=$(mktemp -d /run/pgw-web.XXXXXX)
trap 'kill "$client" $server 2>/dev/null || true; rm -rf "$temp"' EXIT
sleep .3
ip link set peer netns "$client"
nsenter -t "$client" -n ip addr add 100.88.10.2/24 dev peer
nsenter -t "$client" -n ip link set peer up
nft -f pepisgw-tailnet.nft
nft -f pepisgw-tailnet.nft
export temp
python3 -B - <<'PY' &
import os,hashlib,secrets,server,device
device.DATA=device.Path(os.environ['temp'])
# The isolated server cannot start a real power service, even on regression.
server.power.MARKER=device.DATA/'power.json'
server.power.schedule=lambda data:dict(action=data['action'],boot='simulated')
key=secrets.token_hex(16)
salt=b'test'
(device.DATA/'admin').write_bytes(salt+b':'+hashlib.pbkdf2_hmac('sha256',key.encode(),salt,240000))
(device.DATA/'body').write_text(server.json.dumps(dict(user='admin',password=key)))
device.snapshot=lambda:{'version':device.VERSION}
server.listen('tailscale0',443)
PY
server=$!
# Startup time varies under load on the UZ801. Wait for the isolated listener.
for attempt in $(seq 1 50); do
    kill -0 "$server"
    if ss -H -ltn 'sport = :443' | grep -q .; then break; fi
    sleep .3
done
url=https://100.88.10.1
req() {
    nsenter -t "$client" -n curl --noproxy '*' -ksS --max-time 6 -H "Origin: $url" -H "X-Pepis: 1" -H "Content-Type: application/json" -b "$temp/cookie" -c "$temp/cookie" -o "$temp/reply" -w '%{http_code}' "$@"
}
test "$(req "$url/en.js")" = 200
grep -q 'gwEnglish' "$temp/reply"
test "$(req "$url/i18n.js")" = 200
grep -q 'gwLanguage' "$temp/reply"
test "$(req "$url/api/status")" = 401
test "$(req -d '{"action":"reboot"}' "$url/api/power")" = 401
test "$(req "$url/recupero")" = 404
test "$(req --data-binary @"$temp/body" "$url/api/login")" = 200
test "$(req "$url/api/status")" = 200
grep -q '"remote": true' "$temp/reply"
grep -q '"usb": false' "$temp/reply"
test "$(req -d '{"op":"off"}' "$url/api/tailnet")" = 403
test "$(req -d '{"action":"reboot"}' "$url/api/power")" = 202
grep -q simulated "$temp/reply"
python3 -B - <<'PY'
import os,secrets,admin_auth
admin_auth.replace(admin_auth.Path(os.environ['temp']),secrets.token_urlsafe(20))
PY
test "$(req "$url/api/status")" = 401
test "$(req -d '{"action":"reboot"}' "$url/api/power")" = 401
echo "HTTPS Tailscale, sessione e blocco gestione remota OK"
LAB
