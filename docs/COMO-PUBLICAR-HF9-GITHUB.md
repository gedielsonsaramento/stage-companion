# HF9 Samsung — canal GitHub de teste

A candidata HF9 foi preparada offline sobre a base Samsung HF8 (SHA-256 `a8919e8efb8ca258a769c6e92442188150a3a453d72f597db3cc6cce26a0edff`). A publicação da release exige adicionar os assets com autenticação GitHub.

## Release proposta
- Tag: `pwa-hf9-samsung-test`
- Python: `StageCompanion-Samsung-HF9-CANDIDATA.py`
- SHA-256 Python: `5db40998824520443e915b065903db232e0a4ca32766997af15e15d20d4f8d74`
- ZIP: `StageCompanion-HF9-CANDIDATA-PWA-TESTE.zip`
- SHA-256 ZIP: `5db894df86b554fa1f9f78b19e3fca203e806b211ccd8ff14c23a78cf1079f72`

## Atualizador via GitHub (depois que os assets estiverem publicados)
No Termux Samsung:

```bash
curl -fL https://raw.githubusercontent.com/gedielsonsaramento/stage-companion/main/updates/installers/instalar-hf9-samsung.sh -o "$HOME/instalar-hf9-github.sh"
bash "$HOME/instalar-hf9-github.sh" --check
# Abaixo ALTERA o servidor e reinicia; faça apenas em janela de teste:
bash "$HOME/instalar-hf9-github.sh" --apply
```

O instalador só aplica à base HF8 conhecida, valida hash da candidata, faz backup e tenta rollback em falhas. Exige reinício explícito. Não atualizar manifesto principal até verificar que o asset está disponível e a candidata passou em testes. A PWA local do EXE e o plugin precisam de atualizações separadas.

**Estado do canal na criação deste documento: aguardando assets da release. Não afirmar que a release está publicada até confirmar no GitHub.**
