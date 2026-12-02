#!/usr/bin/env bash
# Збирає ZIP скіла «praktyka-vs-lpd»: SKILL.md і scripts/lpd/ (poshuk.py, vidstup_zviazky.py).
# Автор: В'ячеслав Плескач
# Запуск: bash skil/zibraty.sh <тека для результату>
# Результат: <тека>/praktyka-vs-lpd.zip, praktyka-vs-lpd.kliuch (ключ вмісту), praktyka-vs-lpd.versiia.txt (з чого зібрано).
set -euo pipefail
NAZVA="praktyka-vs-lpd"
KORIN="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "${1:?Вкажіть теку для результату}"
OUT="$(cd "$1" && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
S="$TMP/$NAZVA"
komit() { git -C "$1" log -1 --format='%h від %ad — %s' --date=format:%d.%m.%Y; }
mkdir -p "$S/scripts/lpd"
cp "$KORIN/skil/SKILL.md" "$S/"
cp "$KORIN/scripts/poshuk.py" "$KORIN/scripts/vidstup_zviazky.py" "$S/scripts/lpd/"
VERSIIA="case-law-supreme-court_lpd.court.gov.ua (poshuk.py, vidstup_zviazky.py): коміт $(komit "$KORIN")"
( cd "$TMP" && find "$NAZVA" -type f -print0 | xargs -0 sha256sum ) > "$TMP/vmist.txt"

# --- перевірка шляхів, ключ вмісту, ZIP ---
if ( cd "$TMP" && find "$NAZVA" | LC_ALL=C grep -q '[^ -~]' ); then
  echo "Помилка: у скілі є шлях не з ASCII — claude.ai такий ZIP не прийме" >&2; exit 1
fi
KLIUCH="$(LC_ALL=C sort "$TMP/vmist.txt" | sha256sum | cut -c1-12)"
rm -f "$OUT/$NAZVA.zip"
( cd "$TMP" && find "$NAZVA" | LC_ALL=C sort | zip -X -q "$OUT/$NAZVA.zip" -@ )
printf '%s\n' "$KLIUCH" > "$OUT/$NAZVA.kliuch"
printf '%s\n' "$VERSIIA" > "$OUT/$NAZVA.versiia.txt"
echo "Зібрано: $OUT/$NAZVA.zip (ключ вмісту $KLIUCH)"
printf '%s\n' "$VERSIIA"
