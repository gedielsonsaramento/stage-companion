# Samsung/Termux — monitor OTA a cada 60 minutos (procedimento proposto 06/12/2026)

**Objetivo autorizado pelo operador:** o Samsung deve consultar o canal GitHub `samsung-test-auto` a cada **3600 segundos** e instalar automaticamente novas versões autorizadas, sem depender da janela 03:00–04:59 BRT.

**Status:** documentação/procedimento registrado, **execução no Samsung ainda depende de comando local/SSH e conferência dos resultados**. O canal consultado nesta data ainda aponta a HF16; a HF17 de Chat/Links está como candidata, sem release promovida.

## Modificações pontuais no script

Arquivo: `$HOME/stage-auto-update/stage-auto-update.sh`

Alterar no ramo `--daemon`:
```diff
- --daemon) log 'Monitor a cada 15 minutos; janela 03:00-04:59 America/Sao_Paulo'
-   while :;do (run normal) || true;sleep 900;done ;;
+ --daemon) log 'Monitor OTA a cada 60 minutos; instalacao automatica autorizada'
+   while :;do (run force) || true;sleep 3600;done ;;
```

`run force` reaproveita o caminho validado de `--apply-now`, sem mudar verificação de manifesto `schema`, `channel`, URL autorizada, SHA base, SHA da candidata, AST Python, backup, rollback, reinício e teste de `/health`. O script já deve estar corrigido para usar a API GitHub Contents com decodificação Base64, corrigida em HF15.

## Segurança e validação
- Backup do script antes de modificar; verificar `bash -n`.
- Não reiniciar o monitor enquanto `$HOME/stage-auto-update/update.lock` existir; investigar lock antes.
- Substituir apenas se o PID armazenado for confirmado como `stage-auto-update.sh --daemon`; após reiniciar, verificar processo e log.
- O primeiro ciclo ocorre imediatamente após reiniciar o monitor; os seguintes, após 3600s do fim do ciclo anterior, **não em horas redondas**.
- Sem versão nova, manter servidor ativo. Sem rede, o monitor mantém a versão corrente e verifica no ciclo seguinte.
- Expor nova release `pwa-hfN-samsung-test` no canal implica possível instalação imediata. Publicar somente versões aprovadas para testes automáticos.
- Melhorar assinatura criptográfica do manifesto/artefatos numa etapa futura; hash no mesmo manifesto não substitui assinatura da origem.

## Conferir
```bash
bash -n "$HOME/stage-auto-update/stage-auto-update.sh"
bash "$HOME/stage-auto-update/stage-auto-update.sh" --check
tail -n 20 "$HOME/stage-auto-update/daemon-output.log"
curl -fsS http://127.0.0.1:8080/health
```

**Nota:** não alterar os scripts de boot `00-stage-companion` ou `50-stage-github-updater-check`. O `20-stage-auto-update` já inicia o daemon no boot e pode continuar igual.
