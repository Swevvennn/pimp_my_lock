#!/usr/bin/env bash
# Clean uninstaller for pimp_my_lock (restores 42 Le Havre default lock button and shortcut)
set -euo pipefail

BIN_PATH="${HOME}/.local/bin/pimp_my_lock"
CONFIG_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/pimp_my_lock"
DESKTOP_FILE="${HOME}/.local/share/applications/pimp-my-lock-settings.desktop"
EXT_UUID="lockscreen@pimpmylock.sh"
EXT_DST="${HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"

PURGE=0
for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        -h|--help)
            echo "Usage: ./uninstall.sh [--purge]"
            echo "  --purge   Also delete ${CONFIG_DIR}"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 2
            ;;
    esac
done

if [[ -x "${BIN_PATH}" ]]; then
    "${BIN_PATH}" --unset-keybind >/dev/null 2>&1 || true
fi

if command -v gnome-extensions >/dev/null 2>&1; then
    gnome-extensions disable "${EXT_UUID}" >/dev/null 2>&1 || true
    gnome-extensions enable lockscreen@42network.org >/dev/null 2>&1 || true
fi

rm -rf "${EXT_DST}"
rm -f "${BIN_PATH}"
rm -f "${DESKTOP_FILE}"

if [[ "${PURGE}" -eq 1 ]]; then
    rm -rf "${CONFIG_DIR}"
    echo "Removed ${BIN_PATH}, ${EXT_DST}, ${DESKTOP_FILE}, and ${CONFIG_DIR}."
else
    echo "Removed ${BIN_PATH}, ${EXT_DST}, and ${DESKTOP_FILE}."
    echo "Kept your config in ${CONFIG_DIR} (pass --purge to remove it)."
fi
echo "Restored lockscreen@42network.org and GNOME shortcut (reload GNOME with Alt+F2 -> r -> Enter if needed)."
