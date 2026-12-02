# HF10 PWA Samsung — release experimental, 02/12/2026

**Status:** Código da candidata preparado; release asset binário exige publicação com GitHub CLI autenticado. Não confundir publicação do instalador com release pronta.

Base HF9 aprovada: `5db40998824520443e915b065903db232e0a4ca32766997af15e15d20d4f8d74`. Candidata HF10: `315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`.

Mudanças: editor compacto na caixa principal, detecção automática de link, nomes simples no vínculo, opções de identificação/Playback/avisos isoladas em Nome e vínculo; correção de segurança para edição e exclusão das próprias mensagens por chave do dispositivo, sem confiar no nome do remetente.

A HF9 fica preservada até instalar explicitamente a candidata.

## Publicação
Baixar o pacote `StageCompanion-HF10-PUBLICAR-GITHUB.zip` disponibilizado nesta conversa, extrair e executar `PUBLICAR-HF10-GITHUB.ps1` no PC Fernanda (GitHub CLI autenticado). Tag: `pwa-hf10-samsung-test`.

## Instalação, após publicação dos assets
```bash
curl -fL https://raw.githubusercontent.com/gedielsonsaramento/stage-companion/main/updates/installers/instalar-hf10-samsung.sh -o "$HOME/instalar-hf10-github.sh"
bash "$HOME/instalar-hf10-github.sh" --check
# So depois de confirmar check e fora do culto:
bash "$HOME/instalar-hf10-github.sh" --apply
```

O instalador confere SHA, faz backup da HF9, reinicia e tenta rollback se o health falhar. Não modifica PWA local do EXE nem plugin 0.4.50. Teste específico de múltiplos hinos da mesma pessoa segue pendente.
