#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
MODE="${1:---check}"
URL="https://github.com/gedielsonsaramento/stage-companion/releases/download/pwa-hf10-samsung-test/StageCompanion-Samsung-HF10-CANDIDATA.py"
EXPECTED="315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5"
FROM="5db40998824520443e915b065903db232e0a4ca32766997af15e15d20d4f8d74"
ACTIVE="$HOME/storage/downloads/stage_server_0_6B.py"
DIR="$HOME/stage-hf10-github"; CANDIDATE="$DIR/StageCompanion-Samsung-HF10-CANDIDATA.py"
mkdir -p "$DIR"
[ "$MODE" = "--check" ] || [ "$MODE" = "--apply" ] || { echo "Uso: bash $0 --check | --apply"; exit 2; }
echo "[INFO] Baixando HF10 do GitHub para verificacao..."
if ! curl -fL --retry 2 --connect-timeout 12 --max-time 90 -o "$CANDIDATE.part" "$URL"; then
 rm -f "$CANDIDATE.part"; echo "[ERRO] Release HF10 ainda nao publicada."; exit 3
fi
mv "$CANDIDATE.part" "$CANDIDATE"
getsha(){ sha256sum "$1" | awk '{print $1}'; }
[ "$(getsha "$CANDIDATE")" = "$EXPECTED" ] || { echo "[ERRO] SHA-256 HF10 incorreto."; exit 4; }
python - "$CANDIDATE" <<'CHECKPY'
import ast,sys
with open(sys.argv[1], 'rb') as f: ast.parse(f.read(), filename=sys.argv[1])
print('[OK] Sintaxe Python HF10')
CHECKPY
[ -f "$ACTIVE" ] || { echo "[ERRO] Servidor ativo nao encontrado."; exit 5; }
ACTUAL="$(getsha "$ACTIVE")"
echo "[INFO] SHA ativo: $ACTUAL"
echo "[OK] SHA HF10: $EXPECTED"
if [ "$MODE" = "--check" ]; then
 if [ "$ACTUAL" = "$FROM" ]; then echo "[OK] HF9 esperada instalada."
 elif [ "$ACTUAL" = "$EXPECTED" ]; then echo "[OK] HF10 ja instalada."
 else echo "[AVISO] Base diferente; instalacao sera bloqueada."; fi
 echo "[OK] Verificacao apenas. Nenhum arquivo substituido.";exit 0
fi
if [ "$ACTUAL" = "$EXPECTED" ]; then echo "[OK] HF10 ja instalada.";exit 0;fi
[ "$ACTUAL" = "$FROM" ] || { echo "[ERRO] Base diferente da HF9 aprovada; cancelado.";exit 6; }
[ -f "$HOME/stage-restart.sh" ] || { echo "[ERRO] Reiniciador indisponivel.";exit 7; }
BACKUPS="$HOME/stage-hf10-backups";mkdir -p "$BACKUPS"
B="$BACKUPS/stage_server_0_6B-before-hf10-$(date +%Y%m%d-%H%M%S).py"
cp -p "$ACTIVE" "$B"
[ "$(getsha "$B")" = "$FROM" ] || { echo "[ERRO] Backup inconsistente.";exit 8; }
echo "[OK] Backup: $B"
cp "$CANDIDATE" "$ACTIVE"
if [ "$(getsha "$ACTIVE")" != "$EXPECTED" ]; then
 cp "$B" "$ACTIVE";echo "[ERRO] Copia incorreta; restaurada HF9.";exit 9
fi
if ! bash "$HOME/stage-restart.sh"; then
 cp "$B" "$ACTIVE";bash "$HOME/stage-restart.sh" || true
 echo "[ERRO] Reinicio falhou; restaurada HF9.";exit 10
fi
sleep 2
if ! curl -fsS --max-time 12 http://127.0.0.1:8080/health | grep -q "hf10-edit-compact-candidate"; then
 cp "$B" "$ACTIVE";bash "$HOME/stage-restart.sh" || true
 echo "[ERRO] Health nao confirmou HF10; restaurada HF9.";exit 11
fi
echo "[OK] HF10 instalada, health confirmado; backup HF9 preservado."
