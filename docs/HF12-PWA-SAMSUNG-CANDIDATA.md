# HF12 — Samsung/PWA candidata e teste
**Status:** fonte e pacotes HF12 gerados e testados offline. Não publicados na release; não instalados no Samsung.

Base: HF11 SHA256 `686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243`. HF12: `6b91034916dd7e62f3372ee077f14183b35108968030c3061118bb15b5a477ab`. Build `mobile-r8-r18-6-rp1-hf12-rc1-hf12-ota-responsive-candidate`.

## Implementado
- Play/Pausar unificados em um botão alternável com estado confirmado pelo receptor, junto de Parar e Início.
- Correção da autorização visual que dependia do **nome** incluir Playback, apesar de já possuir um token pareado. A API segue exigindo o token real do receptor.
- Iframe visível e compacto (mínimo 200px de altura) e eliminação de barra de rolagem aninhada; painel e composer responsivos.
- Em ⚙ Nome e vínculo: **Atualizações Samsung** com **Verificar atualização** e **Instalar atualização**; token administrativo PC digitado pelo operador e mantido apenas em memória; confirmação e feedback.
- Endpoints com `X-PC-Token`: `GET /api/admin/update-status` (com `?refresh=1`) e `POST /api/admin/install-update` com confirmação exata, versão esperada, trava contra duplicidade.
- Instalador reutiliza `$HOME/stage-auto-update/stage-auto-update.sh --apply-now`, com SHA, backup, restart e health. Nenhuma edição nos arquivos do plugin e EXE.

## Validação
Passaram: `py_compile`, `node --check` dos blocos JS da PWA/receptor, 9 testes de HTTP local (credenciais, confirmação, versão, execução e bloqueio de duplicidade), checksum ZIP. Navegação do Chromium local foi bloqueada por política do ambiente, portanto testes visuais reais ainda são necessários.

## Próximas etapas
O operador baixa o pacote de publicação gerado neste chat e executa `PUBLICAR-HF12-GITHUB.ps1` no PC que possui GitHub CLI autenticado. A release `pwa-hf12-samsung-test` acionará o workflow de promoção do canal OTA. **Quando publicada, o Samsung poderá instalá-la automaticamente das 03:00 às 04:59 BRT**. Publicar apenas quando seguro reiniciar o servidor. Testar a PWA no celular e PC depois de `/health` confirmar HF12.

**A HF11 permanece instalada e como backup conhecido até nova publicação/instalação.**
