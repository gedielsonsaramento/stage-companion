# Atualizacao automatica do Samsung — canal de testes

Status em 02/12/2026: infraestrutura publicada no GitHub; **instalacao unica do monitor no Termux ainda precisa ser confirmada pelo operador**.

## Ativar no Samsung uma unica vez
```bash
curl -fL --retry 2 https://raw.githubusercontent.com/gedielsonsaramento/stage-companion/main/updates/auto/INSTALAR-ATUALIZADOR.sh -o "$HOME/INSTALAR-STAGE-AUTO.sh"
bash "$HOME/INSTALAR-STAGE-AUTO.sh"
bash "$HOME/stage-auto-update/stage-auto-update.sh" --status
```

O instalador cria `$HOME/.termux/boot/20-stage-auto-update` e inicia um processo verificador. **Não substitui o servidor nem o reinicia durante essa instalação inicial**. Respeita o script 00-stage-companion existente.

## Funcionamento
- O monitor lê `updates/auto/channel.json` pelo GitHub a cada 15 minutos.
- HF10 é a base homologada: SHA256 `315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`.
- Só instala quando os SHA256 da versão anterior e da nova forem válidos, o código Python tiver sintaxe correta e o novo `build` for validado.
- Janela de instalação automática: **03:00–04:59**, horário `America/Sao_Paulo`; não reiniciar no culto.
- Cria backup; reinicia via `stage-restart.sh`; consulta `/health`; tenta rollback em falha.
- Em erro de internet, manifesto inconsistente ou base alterada, **não instala**.
- Arquivos e logs: `$HOME/stage-auto-update/`.

## Publicacao automática do manifesto
O workflow `.github/workflows/promote-samsung-release.yml` é acionado quando uma release com a tag `pwa-hfN-samsung-test` é publicada. Ele valida asset, sintaxe, build e hash e atualiza automaticamente `updates/auto/channel.json`. **Requer GitHub Actions habilitado e permissão contents:write para o workflow**.

A criação de uma nova release binária HF11 ainda depende de um pipeline de construção/publicação. Não confundir promoção automática de releases com compilação automática de código.

## Comandos
```bash
bash "$HOME/stage-auto-update/stage-auto-update.sh" --status
bash "$HOME/stage-auto-update/stage-auto-update.sh" --check
bash "$HOME/stage-auto-update/stage-auto-update.sh" --once
# Emergencia: interromper daemon (o servidor Stage continua rodando):
kill "$(cat "$HOME/stage-auto-update/daemon.pid")"
```

`--apply-now` força a janela de manutenção e **pode reiniciar o servidor**; só usar quando necessário. `--check` não instala.

## Limitações
- O monitor se recupera de reboot quando o Termux:Boot é executado pelo Android, mas depende das restrições de bateria/atividade do aparelho.
- O check pós-instalação confirma saúde da API, não todos os fluxos funcionais; regressões visuais ainda requerem testes.
- Não abrange EXE Windows, plugin dos PCs ou PWA local.
