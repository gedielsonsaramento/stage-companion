#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
umask 077
BASE='https://raw.githubusercontent.com/gedielsonsaramento/stage-companion/main/updates/auto'
ROOT="$HOME/stage-auto-update"
mkdir -p "$ROOT" "$HOME/.termux/boot"
curl -fLsS --retry 2 --max-time 30 "$BASE/stage-auto-update.sh" -o "$ROOT/stage-auto-update.sh"
bash -n "$ROOT/stage-auto-update.sh"
cat > "$HOME/.termux/boot/20-stage-auto-update" <<'BOOT'
#!/data/data/com.termux/files/usr/bin/bash
ROOT="$HOME/stage-auto-update"
if [ -f "$ROOT/daemon.pid" ] && kill -0 "$(cat "$ROOT/daemon.pid")" 2>/dev/null;then exit 0;fi
nohup /data/data/com.termux/files/usr/bin/bash "$ROOT/stage-auto-update.sh" --daemon >> "$ROOT/daemon-output.log" 2>&1 < /dev/null &
echo $! > "$ROOT/daemon.pid"
BOOT
chmod 700 "$ROOT/stage-auto-update.sh" "$HOME/.termux/boot/20-stage-auto-update"
echo '[OK] Termux:Boot configurado sem alterar o boot do servidor.'
bash "$ROOT/stage-auto-update.sh" --check
bash "$HOME/.termux/boot/20-stage-auto-update"
echo '[OK] Monitor iniciado; HF10 nao foi reinstalada.'
echo 'Status: bash "$HOME/stage-auto-update/stage-auto-update.sh" --status'
