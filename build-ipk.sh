#!/bin/sh
#
# Buduje pakiety .ipk: panel (app/ i daemon/) oraz pasek glosnosci (osd/).
# Uruchamiany NA KOMPUTERZE: ./build-ipk.sh
#
# Nie wymaga webOS SDK - ipk to zwykle archiwum ar z trzema skladnikami.
# Wystarczy tar i python3.

set -e

SRC_DIR=$(cd "$(dirname "$0")" && pwd)
BUILD_DIR="$SRC_DIR/build"

# Bez argumentu: oba pakiety, kazdy w osobnym przebiegu.
if [ $# -eq 0 ]; then
    rm -rf "$BUILD_DIR"
    "$0" app
    "$0" osd
    exit 0
fi
APP_SRC="$SRC_DIR/$1"

APP_ID=$(sed -n 's/.*"id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$APP_SRC/appinfo.json" | head -1)
VERSION=$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$APP_SRC/appinfo.json" | head -1)
TITLE=$(sed -n 's/.*"title"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$APP_SRC/appinfo.json" | head -1)
VENDOR=$(sed -n 's/.*"vendor"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$APP_SRC/appinfo.json" | head -1)
IPK="$BUILD_DIR/${APP_ID}_${VERSION}_all.ipk"

STAGE="$BUILD_DIR/stage-$1"
rm -rf "$STAGE"
APP_DST="$STAGE/data/usr/palm/applications/$APP_ID"
PKG_DST="$STAGE/data/usr/palm/packages/$APP_ID"
mkdir -p "$APP_DST" "$PKG_DST" "$STAGE/control"

cp "$APP_SRC"/*.json "$APP_SRC"/*.html "$SRC_DIR/app/icon.png" "$APP_DST/"

# Skrypty jada w pakiecie - aplikacja instaluje je stamtad na telewizorze.
if [ "$1" = app ]; then
    cp "$APP_SRC"/*.css "$APP_SRC"/*.js "$APP_SRC/largeIcon.png" "$APP_DST/"
    mkdir "$APP_DST/scripts"
    cp "$SRC_DIR/daemon/wiim_pilot.py" "$SRC_DIR/daemon/wiim-pilot" "$APP_DST/scripts/"
fi
find "$APP_DST" -type f -exec chmod 644 {} +
[ "$1" != app ] || chmod 755 "$APP_DST"/scripts/*

cat > "$PKG_DST/packageinfo.json" <<JSON
{
    "app": "$APP_ID",
    "id": "$APP_ID",
    "loc_name": "$TITLE",
    "package_format_version": 2,
    "vendor": "$VENDOR",
    "version": "$VERSION"
}
JSON

# Uprawnienia musza byc przewidywalne - umask budujacego nie ma tu nic do rzeczy.
find "$STAGE/data" "$STAGE/control" -type d -exec chmod 755 {} +
chmod 644 "$PKG_DST/packageinfo.json"

SIZE=$(du -sk "$STAGE/data" | awk '{print $1 * 1024}')
cat > "$STAGE/control/control" <<CONTROL
Package: $APP_ID
Version: $VERSION
Section: misc
Priority: optional
Architecture: all
Installed-Size: $SIZE
Maintainer: $VENDOR <karol@localhost>
Description: $TITLE - sterowanie WiiM pilotem LG
webOS-Package-Format-Version: 2
webOS-Packager-Version: 1.0.0
CONTROL
chmod 644 "$STAGE/control/control"

cd "$STAGE"
echo '2.0' > debian-binary
# --owner/--group: pliki maja nalezec do roota, a nie do budujacego.
# ustar (a nie gnu): najbardziej zachowawczy format, czytaja go i busybox tar
# na telewizorze, i parsery ipk w narzedziach instalacyjnych.
TAR_OPTS="--owner=0 --group=0 --numeric-owner --format=ustar"
# shellcheck disable=SC2086
tar $TAR_OPTS -czf control.tar.gz -C control control
# shellcheck disable=SC2086
tar $TAR_OPTS -czf data.tar.gz -C data usr
# Archiwum skladamy sami: GNU ar dopisuje "/" do nazw ("debian-binary/"), a ares-package
# z webOS SDK nie. Naglowki maja byc takie jak z SDK.
python3 - "$IPK" debian-binary control.tar.gz data.tar.gz <<'PY'
import sys, time
with open(sys.argv[1], "wb") as out:
    out.write(b"!<arch>\n")
    for name in sys.argv[2:]:
        data = open(name, "rb").read()
        out.write(("%-16s%-12d%-6d%-6d%-8s%-10d`\n" % (name, time.time(), 0, 0, "100644", len(data))).encode())
        out.write(data + b"\n" * (len(data) % 2))
PY

echo "Zbudowano: $IPK"
ls -l "$IPK"
