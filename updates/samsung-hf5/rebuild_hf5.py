#!/usr/bin/env python3
"""Reconstrucao auditavel da HF12-HF5 a partir da release HF12-HF2.

A HF5 somente renomeia a variavel local 'now' do pareamento e identifica
a build corrigida no /health. O SHA-256 final e obrigatoriamente validado.
"""
from pathlib import Path
import hashlib
import re
import sys

BASE_SHA = "49bd5a9f061a99a929e866a7586bacbcaed6cadfa80781afef40a2ca5bfb2b42"
FINAL_SHA = "897e30287860fbdff1d3691e2d435bfcb53ca106f2fdc29f50ee449dc9f58307"
OLD_BUILD = '"build": "mobile-r8-r18-6-rp1-hf12-rc1-play-pwa-actions-hf2"'
NEW_BUILD = '"build": "mobile-r8-r18-6-rp1-hf12-rc1-play-pwa-actions-hf2-hf5-now"'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main():
    if len(sys.argv) != 3:
        raise SystemExit("Uso: rebuild_hf5.py BASE.py HF5.py")
    original = Path(sys.argv[1]).read_bytes()
    if digest(original) != BASE_SHA:
        raise SystemExit("ABORTADO: SHA da HF12-HF2 original nao confere")
    source = original.decode("utf-8")
    begin = source.index("if p == '/api/playback/pair':")
    end = source.index("if p == '/api/playback/ack':", begin)
    block = source[begin:end]
    if block.count("now = time.time()") != 1 or len(re.findall(r"\bnow\b", block)) != 6:
        raise SystemExit("ABORTADO: estrutura do pareamento inesperada")
    source = source[:begin] + re.sub(r"\bnow\b", "pair_now", block) + source[end:]
    if source.count(OLD_BUILD) != 1:
        raise SystemExit("ABORTADO: identificador de build inesperado")
    source = source.replace(OLD_BUILD, NEW_BUILD)
    result = source.encode("utf-8")
    if digest(result) != FINAL_SHA or len(result) != 455062:
        raise SystemExit("ABORTADO: SHA ou tamanho da HF5 nao conferem")
    compile(result, sys.argv[2], "exec")
    Path(sys.argv[2]).write_bytes(result)
    print("OK: HF5 identica ao arquivo homologado; SHA-256", FINAL_SHA)

if __name__ == "__main__":
    main()
