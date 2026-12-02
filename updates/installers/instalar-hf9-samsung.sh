#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
# Stage Companion HF9 - GitHub experimental channel, manual approval for apply
MODE="${1:---check}"
URL="https://github.com/gedielsonsaramento/stage-companion/releases/download/pwa-hf9-samsung-test/StageCompanion-Samsung-HF9-CANDIDATA.py"
EXPECTED="5db40998824520443e915b065903db232e0a4ca32766997af15e15d20d4f8d74"
FROM="a8919e8efb8ca258a769c6e92442188150a3a453d72f597db3cc6cce26a0edff"
ACTIVE="$HOME/storage/downloads/stage_server_0_6B.py"
DIR="$HOME/stage-hf9-github"
CANDIDATE="$DIR/StageCompanion-Samsung-HF9-CANDIDATA.py"
mkdir -p "$DIR"
[ "$MODE" = "--check" ] || [ "$MODE" = "--apply" ] || { echo "Uso: bash $0 --check | --apply"; exit 2; }
echo "[INFO] Baixando candidata HF9 do GitHub (sem instalacao)..."
curl -fL --retry 2 --connect-timeout 12 --max-time 90 -o "$CANDIDATE.part" "$URL" || { rm -f "$CANDIDATE.part"; echo "[ERRO] Asset HF9 ainda indisponivel no GitHub."; exit 3; }
mv "$CANDIDATE.part" "$CANDIDATE"
getsha(){ sha256sum "$1" | awk '{print $1}'; }
[ "$(getsha "$CANDIDATE")" = "$EXPECTED" ] || { echo "[ERRO] SHA-256 do GitHub nao confere. Cancelado."; exit 4; }
python - "$CANDIDATE" <<'PY'
import ast,sys
with open(sys.argv[1], 'rb') as f:
    ast.parse(f.read(), filename=sys.argv[1])
print('[OK] Sintaxe Python')
PY
[ -f "$ACTIVE" ] || { echo "[ERRO] Arquivo ativo inexistente."; exit 5; }
ACTUAL="$(getsha "$ACTIVE")"
echo "[INFO] SHA ativo: $ACTUAL"
echo "[OK] SHA HF9: $EXPECTED"
if [ "$MODE" = "--check" ]; then
 if [ "$ACTUAL" = "$FROM" ]; then
   echo "[OK] Base HF8 esperada."
 elif [ "$ACTUAL" = "$EXPECTED" ]; then
   echo "[OK] HF9 ja instalada."
 else
   echo "[AVISO] Base diferente; nao aplicar antes de investigar."
 fi
 echo "[OK] Somente download e verificacao; nada instalado."
 exit 0
fi
if [ "$ACTUAL" = "$EXPECTED" ]; then echo "[OK] HF9 ja instalada."; exit 0; fi
[ "$ACTUAL" = "$FROM" ] || { echo "[ERRO] Base nao corresponde a HF8 confirmada; sem instalar."; exit 6; }
[ -f "$HOME/stage-restart.sh" ] || { echo "[ERRO] Script de reinicio ausente."; exit 7; }
BACKUPS="$HOME/stage-hf9-backups"
mkdir -p "$BACKUPS"
B="$BACKUPS/stage_server_0_6B-before-hf9-$(date +%Y%m%d-%H%M%S).py"
cp -p "$ACTIVE" "$B"
[ "$(getsha "$B")" = "$FROM" ] || { echo "[ERRO] Backup inconsistente."; exit 8; }
echo "[OK] Backup: $B"
cp "$CANDIDATE" "$ACTIVE"
if [ "$(getsha "$ACTIVE")" != "$EXPECTED" ]; then
 cp "$B" "$ACTIVE"
 echo "[ERRO] Copia inconsistente; restaurada HF8."
 exit 9
fi
if ! bash "$HOME/stage-restart.sh"; then
 cp "$B" "$ACTIVE"; bash "$HOME/stage-restart.sh" || true
 echo "[ERRO] Reinicio falhou; rollback executado."
 exit 10
fi
sleep 2
if ! curl -fsS --max-time 12 http://127.0.0.1:8080/health | grep -q "hf9-candidate"; then
 cp "$B" "$ACTIVE"; bash "$HOME/stage-restart.sh" || true
 echo "[ERRO] Health nao confirmou HF9; rollback executado."
 exit 11
fi
echo "[OK] HF9 instalada, backup preservado, health confirmado."
