#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
v=$(sed -n "s/^VERSION = '\([^']*\)'/\1/p" device.py)
test -n "$v"
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
base=$build/usr/lib/pepisgw
mkdir -p "$base" "$build/DEBIAN" dist
sed "s/@VERSION@/$v/" packaging/control > "$build/DEBIAN/control"
install -m755 packaging/preinst packaging/postinst packaging/prerm "$build/DEBIAN/"
install -Dm755 admin_auth.py "$build/usr/bin/pepisgw-passwd"
cp -R web vendor "$base/"
install -m644 *.py *.service *.timer *.conf *.rules *.nft release.pub docker-daemon.json *.sh pepisgw-report packaging/configure.sh packaging/fastfetch.sh "$base/"
find "$base" -name .DS_Store -delete
chmod -R u+rwX,go+rX "$build/usr"
chmod 755 "$build"
dpkg-deb --root-owner-group -Zgzip -z6 --build "$build" "dist/pepisgw_${v}_arm64.deb"
