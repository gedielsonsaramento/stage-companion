#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
umask 077
ROOT="$HOME/stage-auto-update"
ACTIVE="$HOME/storage/downloads/stage_server_0_6B.py"
URL="https://raw.githubusercontent.com/gedielsonsaramento/stage-companion/main/updates/auto/channel.json"
mkdir -p "$ROOT/backups"
log(){ printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$ROOT/updater.log"; }
sha(){ sha256sum "$1" | awk '{print $1}'; }
window(){ H="$(TZ=America/Sao_Paulo date +%H)"; [ "$H" -ge 3 ] && [ "$H" -lt 5 ]; }
check(){
  [ -f "$ACTIVE" ] || { log 'ERRO: servidor ativo ausente';return 4; }
  if ! curl -fLsS --retry 2 --connect-timeout 10 --max-time 45 -H 'Cache-Control: no-cache' "$URL?ts=$(date +%s)" -o "$ROOT/channel.new"; then
    log 'Aviso: GitHub indisponivel; mantendo versao atual';return 2
  fi
  python - "$ROOT/channel.new" <<'PY' > "$ROOT/fields"
import json,re,sys
d=json.load(open(sys.argv[1]))
if d.get('schema')!=1 or d.get('channel')!='samsung-test-auto' or d.get('enabled') is not True: raise SystemExit('Canal invalido ou inativo')
keys=('version','asset_url','sha256','previous_sha256','build')
for k in keys:
 if not isinstance(d.get(k),str) or not d[k] or any(x in d[k] for x in '\r\n\t'): raise SystemExit('Campo invalido: '+k)
if not re.fullmatch(r'https://github\.com/gedielsonsaramento/stage-companion/releases/download/pwa-hf[0-9]+-samsung-test/StageCompanion-Samsung-HF[0-9]+-CANDIDATA\.py',d['asset_url']): raise SystemExit('Asset fora do repositorio')
for k in ('sha256','previous_sha256'):
 if not re.fullmatch('[0-9a-f]{64}',d[k]): raise SystemExit('SHA incorreto')
if not re.fullmatch('[A-Za-z0-9._-]{10,150}',d['build']): raise SystemExit('Build incorreto')
print('\t'.join(d[k] for k in keys))
PY
  mv "$ROOT/channel.new" "$ROOT/channel.json"
  IFS="$(printf '\t')" read -r VERSION ASSET EXPECTED PREVIOUS BUILD < "$ROOT/fields"
  CURRENT="$(sha "$ACTIVE")"
  log "Canal: $VERSION | SHA ativo: $CURRENT"
  if [ "$CURRENT" = "$EXPECTED" ]; then log "[OK] $VERSION ja instalada; nenhuma acao";return 0;fi
  if [ "$CURRENT" != "$PREVIOUS" ]; then log '[BLOQUEADO] Base nao corresponde a versao anterior autorizada';return 3;fi
  if [ "$1" = "check" ]; then log "Nova $VERSION encontrada; apenas conferencia";return 0;fi
  if [ "$1" != "force" ] && ! window; then log "Nova $VERSION pendente; instalacao automatica entre 03:00 e 05:00 BRT";return 0;fi
  [ -f "$HOME/stage-restart.sh" ] || { log 'Reiniciador ausente';return 4; }
  log "Baixando release $VERSION"
  if ! curl -fLsS --retry 2 --connect-timeout 12 --max-time 150 "$ASSET" -o "$ROOT/candidate.part";then
    log 'Download falhou; nenhuma alteracao';return 2
  fi
  [ "$(sha "$ROOT/candidate.part")" = "$EXPECTED" ] || { rm -f "$ROOT/candidate.part";log 'Hash nao confere; bloqueado';return 5; }
  python - "$ROOT/candidate.part" "$BUILD" <<'PY'
import ast,sys
b=open(sys.argv[1],'rb').read()
ast.parse(b,filename=sys.argv[1])
if ('"build": "'+sys.argv[2]+'"').encode() not in b: raise SystemExit('Build nao corresponde ao manifesto')
PY
  mv "$ROOT/candidate.part" "$ROOT/candidate.py"
  [ "$(sha "$ACTIVE")" = "$PREVIOUS" ] || { log 'Base mudou durante o download';return 6; }
  BACKUP="$ROOT/backups/server_before_$VERSION-$(date +%Y%m%d-%H%M%S).py"
  cp -p "$ACTIVE" "$BACKUP"
  [ "$(sha "$BACKUP")" = "$PREVIOUS" ] || { log 'Falha no backup';return 6; }
  log "Backup: $BACKUP"
  cp "$ROOT/candidate.py" "$ACTIVE"
  if [ "$(sha "$ACTIVE")" != "$EXPECTED" ]; then
    cp "$BACKUP" "$ACTIVE";log 'Copia falhou; restaurada';return 6
  fi
  if ! bash "$HOME/stage-restart.sh" >> "$ROOT/updater.log" 2>&1;then
    cp "$BACKUP" "$ACTIVE";bash "$HOME/stage-restart.sh" >> "$ROOT/updater.log" 2>&1 || true
    log 'Reinicio falhou; rollback';return 7
  fi
  sleep 2
  if ! curl -fsS --max-time 12 http://127.0.0.1:8080/health | python -c 'import json,sys; d=json.load(sys.stdin);sys.exit(0 if d.get("ok") and d.get("build")==sys.argv[1] else 1)' "$BUILD";then
    cp "$BACKUP" "$ACTIVE";bash "$HOME/stage-restart.sh" >> "$ROOT/updater.log" 2>&1 || true
    log 'Health falhou; rollback';return 8
  fi
  log "[OK] $VERSION instalada automaticamente e health confirmado"
}
run(){
  if ! mkdir "$ROOT/update.lock" 2>/dev/null;then log 'Outra verificacao em andamento';return 0;fi
  trap 'rmdir "$ROOT/update.lock" 2>/dev/null || true' EXIT
  check "$1"
}
case "$1" in
 --check) run check ;;
 --once) run normal ;;
 --apply-now) run force ;;
 --daemon) log 'Monitor a cada 15 minutos; janela 03:00-04:59 America/Sao_Paulo'
   while :;do (run normal) || true;sleep 900;done ;;
 --status) printf 'SHA ativo: ';sha "$ACTIVE";tail -n 20 "$ROOT/updater.log" 2>/dev/null || true ;;
 *) echo 'Uso: --check | --once | --apply-now | --daemon | --status';exit 2 ;;
esac
