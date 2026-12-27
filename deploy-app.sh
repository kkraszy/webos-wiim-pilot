#!/bin/sh
#
# Buduje oba pakiety ipk (panel i pasek glosnosci) i instaluje je na telewizorze przez SSH.
# Uruchamiany NA KOMPUTERZE: ./deploy-app.sh [IP_TV]
#
# Po instalacji ikona "WiiM Pilot" pojawia sie w menu telewizora (Home -> Aplikacje).
# Alternatywa bez SSH: skopiowac ipk na pendrive i zainstalowac go
# z poziomu Homebrew Channel (zakladka "Install from file"/lokalny plik).

set -e

TV_IP=${1:-192.168.18.123}
TV_USER=${TV_USER:-root}
SRC_DIR=$(cd "$(dirname "$0")" && pwd)

# Dropbear na telewizorze bywa stary - wymusza starsze algorytmy.
SSH_OPTS="-o StrictHostKeyChecking=accept-new -o HostKeyAlgorithms=+ssh-rsa -o PubkeyAcceptedKeyTypes=+ssh-rsa"

# Logowanie haslem: TV_PASS=alpine ./deploy-app.sh ...  (wymaga sshpass).
SSH="ssh"
SCP="scp -O"
if [ -n "$TV_PASS" ]; then
    if command -v sshpass >/dev/null 2>&1; then
        SSH="sshpass -p $TV_PASS ssh"
        SCP="sshpass -p $TV_PASS scp -O"
        SSH_OPTS="$SSH_OPTS -o PreferredAuthentications=password"
    else
        echo "TV_PASS ustawione, ale brak sshpass - bede pytac o haslo." >&2
    fi
fi

"$SRC_DIR/build-ipk.sh"

install_app() {
APP_ID=$(sed -n 's/.*"id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$SRC_DIR/$1/appinfo.json" | head -1)
VERSION=$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$SRC_DIR/$1/appinfo.json" | head -1)
IPK="$SRC_DIR/build/${APP_ID}_${VERSION}_all.ipk"
REMOTE_IPK="/tmp/$(basename "$IPK")"

echo "==> Kopiuje ${IPK} na ${TV_USER}@${TV_IP}:${REMOTE_IPK}"
# shellcheck disable=SC2086
$SCP $SSH_OPTS "$IPK" "${TV_USER}@${TV_IP}:${REMOTE_IPK}"

echo "==> Instaluje ${APP_ID} na telewizorze"
# Czekamy na wynik i dopiero wtedy kasujemy pakiet: instalator czyta go w tle.
# shellcheck disable=SC2086
$SSH $SSH_OPTS "${TV_USER}@${TV_IP}" "
    L=/tmp/wiim-pilot-install.log
    luna-send -i luna://com.webos.appInstallService/dev/install \
        '{\"id\":\"${APP_ID}\",\"ipkUrl\":\"${REMOTE_IPK}\",\"subscribe\":true}' > \$L 2>&1 &
    P=\$!; i=0; ok=1
    while [ \$i -lt 60 ]; do
        sleep 1; i=\$((i + 1))
        if grep -qE '\"state\" ?: ?\"installed\"' \$L; then ok=0; break; fi
        if grep -qiE 'fail|errorText|\"returnValue\" ?: ?false' \$L; then break; fi
    done
    kill \$P 2>/dev/null
    [ \$ok -eq 0 ] || { echo 'INSTALACJA NIEUDANA, odpowiedz telewizora:'; cat \$L; }
    rm -f ${REMOTE_IPK} \$L
    exit \$ok
"
}

install_app osd
install_app app

echo
echo "Gotowe. Ikona 'WiiM Pilot' powinna byc w menu telewizora."
echo "Uruchomienie recznie:"
echo "  ssh ${TV_USER}@${TV_IP} 'luna-send -n 1 -f luna://com.webos.applicationManager/launch '\''{\"id\":\"${APP_ID}\"}'\'''"
