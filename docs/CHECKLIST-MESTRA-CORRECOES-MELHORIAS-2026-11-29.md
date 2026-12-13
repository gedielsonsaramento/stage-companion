<!-- STATUS-MESTRE-13-12-2026 -->
# Estado atual do Stage Companion — leitura obrigatória (13/12/2026)

**Este arquivo contém o histórico acumulado e pode ter declarações antigas que foram superadas.** Para distinguir o que está **em operação**, **validado**, **publicado**, **em teste** e **pendente**, consulte primeiro [STATUS-MESTRE-STAGE-COMPANION.md](STATUS-MESTRE-STAGE-COMPANION.md).

**Resumo:** Samsung reportado como HF18 pela ponte, mas canal OTA GitHub aponta HF17; EXE PC de ensaio HF18-RC7 online, Playback intermitente; plugin de ensaio 0.4.72, mas canal de testes GitHub publica 0.4.53; inicialização automática configurada sem boot validado; correções de estabilidade, múltiplos receptores, vínculo sem código, vidro/clipe/neon, X individual e VISITANTES piscando **pendentes**.

---

## HF17 — efeito vidro ASUS → Samsung: pronta para liberar OTA (06/12/2026)
- [x] Recriada candidata HF17 sobre HF16 com SHA base `a8457bf251b6579c64bda898bbd3b0fff951bbfa2777904ee9f2e7df29f289d3`, usando segunda implementação ASUS aprovada documentada em `docs/PWA-CHAT-LINKS-VIDRO-2026-12-04.md`.
- [x] HF17 build `mobile-r8-r18-6-rp1-hf17-chat-glass-asus-approved-candidate`; SHA final `e38c5a7535af617b8c70fd33d1282c6474d7a940ab2b48b6a179f841dec3eba3`. CSS de desfoque no pseudo-elemento e JavaScript com atualização ao abrir Chat e ao aplicar aparência; sem imagem de demonstração, preservando os controles/mídias HF16.
- [x] Sintaxe Python AST e três scripts JS `node --check`, ZIP CRC validados. Pacote de publicação Windows `StageCompanion-HF17-CHAT-VIDRO-PUBLICACAO-GITHUB.zip` preparado, com script PowerShell que verifica SHA interno, autenticação GitHub CLI, inexistência de tag e confirmação `PUBLICAR-HF17`.
- [x] Metadados e documentação de candidata HF17 corrigidos no GitHub com SHA final.
- [ ] **Release binária HF17 não criada automaticamente pelo conector GitHub desta sessão**. Publicar no Windows executando publicador com `gh release create`, como nas HF14–HF16; só então o workflow promove OTA. Canal HF16 permanece ativo até confirmação de nova release.
- [ ] **ATENÇÃO:** Samsung configurado para consulta e instalação automática aproximadamente a cada uma hora. A publicação HF17 poderá reiniciar servidor em qualquer horário; executar apenas em janela segura, depois confirmar `/health` e homologar visual com wallpaper real.

## HF17 plugin 0.4.57 — investigação do Parar lento (03/12/2026)
- [x] Código real analisado: plugin 0.4.56, `dist/ui/team-chat.js`; handlers `teamPlaybackStop` e `teamPlaybackStart` usam mesma `sendPlaybackCommand()` e mesma ponte autenticada `POST /api/playback/control`, diferindo apenas em `stop` / `restart`. O retorno do celular rápido e outros comandos do plugin rápidos não comprova falha de servidor.
- [x] Suspeita verificável: plugin consultava `/api/playback/status` a cada **2.500 ms**, além de permitir requisições de status sobrepostas. HF16 PWA celular usa intervalo menor. Pode haver demora no **feedback visual**, mas não assumir que é a causa do atraso real do som.
- [x] Preparada candidata **plugin 0.4.57 HF17**, ZIP `StageCompanion-Plugin-0.4.57-HF17-PARAR-LATENCIA-DIAGNOSTICO-TESTE.zip`, SHA256 `a25d52d1098b12c019b14c0f105e2b6ee8e2f3ab125274399664ab0ee18f6171`, com status geral 1.200 ms, polling de confirmação de Parar 450 ms e trava de requisições simultâneas.
- [x] Feedback observável no plugin: tempo de aceite HTTP `envio` e tempo até ACK do receptor `ACK`, sem confirmar sucesso antes da resposta.
- [x] Mudanças limitadas a `dist/ui/team-chat.js` e `manifest.json`; código principal, abas de Harpa/Setlist, EXE, atualizador e Samsung HF16 intocados. JS `node --check`, ZIP CRC e estrutura raiz validados.
- [ ] **Candidata NÃO instalada nem homologada**: importar manualmente em somente um PC de testes; comparar momento real em que o áudio para versus feedback do botão. Registrar tempos para YouTube e MP3/M4A, além dos controles Play/Pausar e Início.
- [ ] Se o áudio ainda demora com aceite HTTP baixo e ACK alto, investigar ponte EXE e receptor. Se áudio para imediatamente e UI tarda, corrigir sincronização visual. Caso contrário, reunir logs antes de mexer no servidor.
- [ ] Bug independente de download de fotos pelo plugin e HEIC ainda pendentes.

## HF16 Playback — homologação 6/7, botão Parar lento apenas no plugin (03/12/2026)
- [x] **Play/Pausar no plugin**: resposta rápida.
- [ ] **Parar no plugin**: ainda apresenta atraso; usuário classificou `slow`, não `fail`. Tempo em milissegundos não informado.
- [x] **Início no plugin**: resposta rápida.
- [x] **Play/Pausar no celular**: resposta rápida.
- [x] **Parar no celular**: resposta rápida.
- [x] **Início no celular**: resposta rápida.
- [x] Todas as cinco correções da HF15 permaneceram funcionando após HF16.
- **Diagnóstico inicial:** como o `Parar` funciona rapidamente pela PWA do celular e demais comandos do plugin também são rápidos, priorizar investigação **pontual do caminho Parar no plugin 0.4.56**, evitando outra mudança ampla no servidor Samsung. Inspecionar handler do botão, envio HTTP, desabilitação temporária, estado do player, timeout e confirmação/ACK, comparando `Parar` contra `Início` e Play/Pausar; verificar diferença entre latência real e atualização visual. Não atribuir causa sem logs/medição.
- [ ] Instrumentar tempos `click → request`, `request → accepted`, `accepted → receiver ACK`, `ACK → UI` no plugin e, se necessário, no receptor para comparação.
- [ ] Criar **correção restrita ao plugin** se comprovado defeito local; manter Samsung HF16 e preservar sete funções avaliadas, Harpa, Oportunidade e Setlist.
- **Situação:** HF16 **parcialmente homologada (6/7)**; não declarar problema resolvido até validar `Parar` do plugin.

## HF16 Samsung — instalação confirmada em campo (03/12/2026)
- [x] Atualizador `stage-auto-update.sh --check` detectou HF16 sobre base HF15; `--apply-now` baixou candidata e criou backup.
- [x] Usuário confirmou `/health` com `ok:true` e `build:"mobile-r8-r18-6-rp1-hf16-playback-latency-candidate"`, PWA pública ativa e 2 clientes (1 PWA + 1 PC).
- [x] Log em 03/12/2026 00:08:31 BRT: `[OK] HF16 instalada automaticamente e health confirmado`; restart terminou com SSH porta 8022 e Nginx portas 8081/8443 ativos.
- [ ] **Homologar correção de latência:** medir tempos de aceite e ACK do receptor para Play/Pausar, Parar, Início, tanto no plugin Spresenter como no controle remoto do celular; confirmar ausência de novos atrasos.
- [ ] **Verificar preservação das cinco correções HF15:** gesto de áudio ao iniciar/recarregar, MP3/M4A só áudio, Chat/Links sem caixa de vídeo, YouTube em player separado e visível. O log de reinício não verificou HTTPS público externo.
- **Status:** HF16 instalada e servidor saudável, comportamento funcional ainda pendente de testes.

## HF16 Playback — investigação de atraso e candidata de testes (03/12/2026)
- [x] Usuário detalhou reprovação da HF15 (5/6): **comandos chegam com atraso tanto pelo plugin como pelo celular**; não se trata de comandos completamente indisponíveis. Manter demais 5 testes homologados.
- [x] Código da HF15 analisado: receptor consultava `/api/playback/next` a cada 900 ms sem guarda de requisição em andamento; controle PWA consultava status a cada 2,5 s, criando latência visual adicional ao retorno confirmado.
- [x] Candidata HF16 `mobile-r8-r18-6-rp1-hf16-playback-latency-candidate`, SHA256 `a8457bf251b6579c64bda898bbd3b0fff951bbfa2777904ee9f2e7df29f289d3`, sobre base HF15 SHA256 `4a8d94b360b467fe4f5a6fcb2fedfc071dd8cef15855b6b6d9bc445ce3164a47`.
- [x] Ajustados polling de receptor para 500 ms e status de controle para 850 ms (ativo/pendente), bloqueio de consultas simultâneas, retorno visual com tempo entre envio HTTP/ACK do receptor, preservando layout, arquivos de áudio e player YouTube.
- [x] Python AST/compilação, 3 scripts JS `node --check`, ZIP CRC aprovados. Artefato de teste `StageCompanion-HF16-PLAYBACK-LATENCIA-CANDIDATA-TESTE.zip` gerado localmente. Metadados em `updates/candidates/hf16-playback-latency.json` registrados no GitHub.
- [ ] **Nenhuma release HF16 publicada, OTA e Samsung permanecem HF15.** Testar latência em campo com plugin 0.4.56 e celular, observando tempos informados e os 5 testes já aprovados, antes de publicar candidato.
- [ ] Caso atraso continue, coletar tempo de aceite HTTP versus ACK do receptor e diferenciar atraso de rede/WAN, polling, carregamento YouTube e sincronização da UI do plugin (plugin pode ter polling próprio); avaliar upgrade mais profundo apenas com dados.

## HF15 Playback — homologação de campo 5/6, comandos remotos falharam (03/12/2026)
- [x] PC Playback não exige indevidamente ativação de áudio e vídeo ao abrir.
- [x] Após atualizar a página, reprodução/desbloqueio de áudio se comporta conforme bloqueios reais do navegador.
- [x] Arquivo MP3/M4A reproduz somente áudio, sem abrir vídeo.
- [x] Chat/Links não exibe mais caixa grande de vídeo.
- [x] YouTube reproduz em player separado, com vídeo visível.
- [ ] **REGRESSÃO/BUG CRÍTICO:** usuário reprovou teste `Play/Pausar, Parar e Início funcionam pelo plugin e pelos controles remotos` após instalar HF15. Ainda não foi informado quais botões/dispositivos falham nem o sintoma específico. Investigar fluxo completo comando plugin 0.4.56/PWA mobile → API Samsung HF15 → receptor PC, autenticação/pareamento, estado/mídia, ACK e temporização/polling; comparar com HF14 homologada anteriormente.
- [ ] Não homologar HF15 para reprodução remota até corrigir e repetir testes em plugin e celular, para arquivos MP3/M4A e YouTube, incluindo após atualizar página.
- **Resultado:** 5 de 6 testes aprovados; servidor ativo e health OK, mas operação remota **NÃO aprovada**.

## HF15 Samsung — instalação e atualização OTA confirmadas (03/12/2026)
- [x] O usuário aplicou no Termux uma correção pontual do `stage-auto-update.sh`: consulta do manifesto via GitHub Contents API com decodificação Base64, preservando validações existentes. Backup do script em `$HOME/stage-auto-update/stage-auto-update.sh.bak-API-HF15`.
- [x] Sintaxe `bash -n` aprovada e `--check` detectou nova HF15 enquanto o SHA ativo ainda era `aee8c81b1ea270769ae812cc4d7aeacbff0ebd24d24d8f635650e2363420f193` (HF14).
- [x] Execução `--apply-now` em 02/12/2026 23:56 BRT: release HF15 baixada; backup HF14 `$HOME/stage-auto-update/backups/server_before_HF15-20261202-235632.py`; resultado `[OK] HF15 instalada automaticamente e health confirmado`.
- [x] `/health` retornou `ok:true`, `build:"mobile-r8-r18-6-rp1-hf15-playback-gesture-layout-candidate"`, `public_pwa:true`, 1 cliente PWA e 1 PC ativos.
- [ ] **Homologação funcional do PC Playback ainda pendente**: refresh e desbloqueio de áudio, arquivo MP3/M4A sem player de vídeo, vídeo YouTube separado e visível, controle remoto Play/Pausar, Parar, Início e reconexão.
- [ ] Futuro: incorporar a correção do `stage-auto-update.sh` ao pacote oficial de instalação do Samsung, para evitar cache do endpoint raw em outras instalações.

## HF15 Playback — candidata técnica preparada (03/12/2026)
- [x] Inspecionado o código real `PLAYBACK_PAGE` e o iframe do Chat/Links na HF14 instalada.
- [x] **Correção de origem:** removido bloqueio artificial `if(!unlocked)` que rejeitava todo Play após refresh. Agora o botão de gesto local só aparece se o navegador realmente bloquear a reprodução; mantém aviso e erro para operador.
- [x] **Correção de tipo:** playback de arquivo `file` sem extensão passa a carregar MIME validado do servidor; `audio/*` usa `<audio>`, `video/*` usa `<video>`.
- [x] **Layout:** receptor foi retirado do fluxo do histórico Chat/Links sem recarregar iframe; vídeo do YouTube permanece VISÍVEL em superfície separada quando reproduzido. Não foi criada extração de áudio do YouTube, proibida/não suportada pela API oficial.
- [x] Candidata local HF15 `mobile-r8-r18-6-rp1-hf15-playback-gesture-layout-candidate`, SHA256 `4a8d94b360b467fe4f5a6fcb2fedfc071dd8cef15855b6b6d9bc445ce3164a47`; ZIP `StageCompanion-HF15-PLAYBACK-CANDIDATA-TESTE.zip` validado com Python AST, Node syntax JS e CRC.
- [ ] Testes de interface/áudio com Chrome e Edge reais e plugin/controles 0.4.56. Teste automatizado de navegador não executado (ambiente bloqueou acesso localhost); **não afirmar homologação funcional**.
- [ ] Sem release OTA, sem mudança no canal automático. Samsung permanece HF14 até aprovação de campo e publicação controlada.
- [ ] Separadamente permanecem pendentes HEIC/HEIF e download de fotos no plugin Spresenter.

## HF15 — PC Playback: desbloqueio recorrente e vídeo indevido (03/12/2026)
- [ ] **Falha reproduzida pelo operador após HF14 Samsung:** ao abrir/atualizar a PWA do receptor Playback, o navegador solicita novamente `Ativar áudio e vídeo`. Investigar rotina de boot, recriação do player, autoplay policy/gesture, state hydration e persistência de status na sessão; não prometer bypass de políticas de autoplay. Meta: desbloqueio no máximo uma vez por contexto permitido e aviso discreto somente se realmente bloqueado.
- [ ] **Vídeo ainda aparece no receptor:** mover player/área de vídeo para visualização dedicada e remover bloco de vídeo do Chat/Links. Para arquivos próprios/autorizados de áudio, usar `<audio>` nativo sem painel visual; para links do YouTube, manter player visual conforme requisitos da API/termos, sem ocultá-lo ou extrair trilha de áudio.
- [ ] Preservar pareamento independente, sincronização PC receptor ↔ controles remotos móveis e plugin 0.4.56; Play/Pausar único, Parar e Início; validar após refresh, troca de rota, navegador reiniciado e sem mídia ativa. Garantir feedback quando autoplay exige clique.
- [ ] Testar Chrome e Edge, desbloqueio após reload, permissão de áudio, vídeo carregado apenas sob demanda, controles remotos pós-reconexão, áudio mp3/m4a e YouTube visível no player dedicado.
- **Status:** bugs reportados em campo na HF14; nova correção ainda não implementada. Não alterar canal OTA até testes.

## Homologação em campo HF14 mídia — 7/8 testes (03/12/2026)
- [x] Miniaturas JPG/PNG compactas na PWA.
- [x] Fotos verticais sem cortes.
- [x] Toque na foto abre visualização ampliada.
- [x] Fechar visualização retorna corretamente ao Chat/Links.
- [x] Vídeos só abrem ao acionar Reproduzir.
- [x] Download do arquivo original funciona **na PWA**.
- [x] Mensagens, Harpa, Oportunidade de Louvor e Playback seguem funcionando após HF14.
- [ ] **HEIC/HEIF: teste pendente ou não aprovado**, sem indicação suficiente para afirmar se é bug de fallback ou formato não suportado no browser. Verificar com arquivo real HEIC/HEIF, captura e comportamento em Chrome/Edge; preservar download original e planejar conversão JPEG/WebP via PC/EXE (não sobrecarregar Termux legacy).
- [ ] **Bug independente:** download de fotos **pelo plugin Spresenter**, ainda não corrigido. Não confundir com download da PWA, aprovado.
- **Classificação:** HF14 mídia aprovada parcialmente (7/8 testes). Não declarar compatibilidade HEIC concluída.

## HF14 mídia — Samsung confirmado ativo por /health (03/12/2026)
- [x] Operador confirmou `curl -sS http://127.0.0.1:8080/health` retornando `ok:true`, `public_pwa:true` e `build:"mobile-r8-r18-6-rp1-hf14-media-cards-candidate"`.
- [x] Atualização HF14 efetivamente em execução no Samsung; clientes conectados na consulta: `pwa_clients_active:1`, `pc_clients_active:1`, `clients_total_active:2`.
- [ ] **Homologação de mídias ainda pendente:** comparar prévias de JPG e PNG, imagem vertical/ampliada e vídeo reproduzido sob demanda, confirmar baixar arquivo original e verificar fallback HEIC/HEIF.
- [ ] **Não interpretar HF14 mídia como HF14 integrada:** nova aba/controles do plugin 0.4.56 testados separadamente; conversão real HEIC e download de fotos do plugin ainda pendentes.

## HF14 mídia — publicação e promoção OTA confirmadas (03/12/2026)
- [x] Usuário executou `PUBLICAR-HF14-MIDIA-GITHUB.ps1` e confirmou `PUBLICAR`; release `pwa-hf14-samsung-test` criada.
- [x] Leitura direta de `updates/auto/channel.json`: versão `HF14`, asset `StageCompanion-Samsung-HF14-CANDIDATA.py`, SHA256 `aee8c81b1ea270769ae812cc4d7aeacbff0ebd24d24d8f635650e2363420f193`, SHA anterior HF13 `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40`, build `mobile-r8-r18-6-rp1-hf14-media-cards-candidate`.
- [ ] Confirmar instalação automática ou manualmente acionada no Samsung por `--status` e `/health`. Não homologar apenas pela publicação.
- [ ] Testar imagens vertical/horizontal JPG/PNG, vídeos sob demanda, HEIC fallback e download original na PWA após instalação. Download de imagens no plugin ainda é bug independente e não corrigido nesta candidata.

## HF14 Samsung — candidata pontual para cards de mídia (03/12/2026)
- [x] A pedido do usuário, criada candidata isolada HF14 para **corrigir a caixa enorme de visualização de imagens** no Chat/Links sem redesenhar a PWA. Base HF13 SHA `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40`.
- [x] Nova candidata `mobile-r8-r18-6-rp1-hf14-media-cards-candidate` com SHA256 `aee8c81b1ea270769ae812cc4d7aeacbff0ebd24d24d8f635650e2363420f193`: miniaturas pequenas com proporção preservada, nome truncado, lightbox, vídeo sob demanda, lazy loading até 4 MiB, fallback de formatos e download original preservado.
- [x] Classificação por extensão/MIME para JPG/JPEG, PNG, WebP, GIF, AVIF, BMP, HEIC/HEIF, MP4/WebM/MOV/M4V/OGV, formatos comuns de áudio; **prévia depende do codec nativo**. HEIC tenta nativo, com fallback; conversão HEIC para JPEG/WebP no PC **ainda não implementada**.
- [x] Sintaxe Python + dois scripts JS extraídos e integridade ZIP aprovadas. Gerado pacote de publicação `StageCompanion-HF14-MIDIA-PUBLICACAO-GITHUB.zip` com publicador PowerShell e confirmação explícita.
- [x] Metadados e documentação `updates/candidates/hf14-media-cards.json`, `docs/HF14-PWA-MIDIA-CARDS-CANDIDATA.md` publicados no GitHub.
- [ ] Release binária HF14 **não publicada**; `updates/auto/channel.json` ainda deve permanecer apontando para HF13, até que operador aprove e publique via GitHub CLI. Após publicar, verificar promoção Actions, `/health` e testar mídias na PWA real.
- [ ] Bug separado de **download de fotos pelo plugin Spresenter** segue pendente. HF14 mídia não corrige plugin e não altera EXE; integração HEIC por conversão no PC também pendente.

## HF14 — receptor PC: remover caixa de vídeo do Chat/Links (03/12/2026)
- [ ] Captura real do notebook usado como receptor Playback mostra painel superior vazio `PC Playback · Conectado` e grande área reservada a vídeo, apesar de `0 mensagens`. Remover ambos do **Chat/Links**, preservando visual e navegação existentes, sem novo dashboard.
- [ ] Chat/Links não deve carregar iframe/YouTube API ao abrir. Manter indicador de conexão discreto e histórico/compositor sem espaço reservado a mídia.
- [ ] Receptor YouTube deve utilizar visualização dedicada e player visível ao reproduzir; **não anunciar áudio-only do YouTube nem ocultar player em reprodução**. Para verdadeiro áudio sem vídeo, usar mídia de áudio própria/autorizada com player HTML5, compatível com o navegador.
- [ ] Preservar controle remoto autenticado Play/Pausar, Parar e Início, estado sincronizado, reconexão, autoplay/unlock e compatibilidade do plugin 0.4.56 com Samsung HF13 durante migração.
- [ ] Testar performance de abertura da PWA em PC com e sem Playback, consumo de rede, áudio e transição de player dedicado; nenhuma mudança de produção até homologação HF14.
- **Status:** correção solicitada e catalogada; não implementada ou publicada nesta etapa. Samsung HF13 continua ativo.

## Bug pendente — download de fotos pelo plugin Spresenter (03/12/2026)
- [ ] **Falha confirmada em campo pelo operador:** ao tentar baixar fotos/anexos de imagem recebidos no **Chat/Links do plugin Spresenter**, o download não é concluído. Registrado novamente após testes do plugin 0.4.56/HF14; não confundir com problema separado de prévia HEIC/HEIF na PWA.
- [ ] Inspecionar os botões de download e a ação `Tentar novamente`, URLs retornadas pelo Samsung, autenticação/sessão, ponte de rede/EXE, salvamento no PC, nome e MIME de arquivos. Investigar por que o card indica `Salvo no PC` e simultaneamente `Indisponível no PC network`.
- [ ] Exibir feedback de sucesso/falha real, HTTP status e logs sem expor tokens; adicionar teste com JPG/PNG e HEIC, preservando download do original independentemente da possibilidade de prévia.
- [ ] Incluir correção na **próxima candidata integrada do plugin**; instalação manual de ZIP. Evitar alterar funções homologadas: pareamento, controles remotos, Playback, Harpa, Oportunidade e Setlist.
- **Status:** bug catalogado; causa-raiz ainda não identificada e correção ainda não implementada.

## Plugin 0.4.56 — pareamento e comandos aprovados em campo (03/12/2026)
- [x] Captura do plugin mostra aba `CONTROLES REMOTOS` com geração de código de receptor e de código independente para controle remoto, ambos exibidos com prazo de 10 minutos.
- [x] Usuário confirmou em campo que os comandos **funcionam no PC Playback e no controle remoto** com o plugin candidato 0.4.56, usando Samsung HF13.
- [x] Integração básica da operação de gerar código de controle remoto via ponte local funcionou em campo, superando a pendência levantada na criação da candidata.
- [ ] Confirmar explicitamente o uso de **dois controles remotos simultâneos**, sem perder o vínculo do receptor, e persistência após reiniciar PC/Samsung.
- [ ] Validar comandos Play/Pausar, Parar e Início **em cada card** e estados sincronizados após ações remotas; o relato confirma controles gerais, mas não detalha cada cenário.
- [ ] Corrigir download de anexos no plugin e suportar miniaturas HEIC/HEIF; terminar layout limpo do Chat/Links e configuração em painel separado.
- [ ] 0.4.56 ainda é **candidata de testes**, sem publicação da release final e sem homologação completa; Samsung permanece HF13.

## Plugin 0.4.56 — primeira integração de controles remotos e cards (03/12/2026)
- [x] Gerada candidata **plugin 0.4.56** a partir da 0.4.55 aprovada visualmente. ZIP com estrutura na raiz e SHA256 `d7a1e7c576e98deca5d936cda76004578ca862fdfea6edcedd1d5d7298e712d9` (121965 bytes).
- [x] Aba **CONTROLES REMOTOS** inserida ao lado de Chat/Links. Código do receptor, botão Vincular, estado e controles avançados foram **movidos do Chat/Links para a nova aba**, sem duplicar os IDs HTML. Ordem antiga personalizada das abas de 5 itens é migrada para 6 sem descartar preferências.
- [x] Cards de mídia YouTube/arquivo com **Play/Pausar único**, **Parar** e **Início**, exibidos no card; Parar/Início somente habilitados para mídia ativa conforme estado do receptor. Removido `Copiar link` e incluído `Compartilhar` para URLs.
- [x] Incluída interface para solicitar código de **controle remoto separado** através da sessão do operador e da ponte EXE (`POST /api/playback/control`, ação `pair_remote`); informa claramente quando ponte EXE não aceita ação. **Integração real do EXE ainda não comprovada**: Samsung HF13 usa internamente `/api/pc/playback` com `action=pair_remote` e autenticação de PC; não encaminhar tokens públicos diretamente.
- [x] Sintaxe do JS de chat, updater e script HTML embutido verificada com Node; árvore HTML inspecionada, IDs sem duplicação e integridade ZIP aprovada.
- [ ] **Testes em campo:** confirmar geração de código remoto, ações `stop` e `restart` por EXE (o endpoint Samsung `/api/pc/playback` observado admite play/pause/forward/back/restart, sem stop; a ponte local pode exigir revisão), comportamento do card ativo e status após ACK, UI da nova aba em ambos PCs.
- [ ] Download de mídia pelo plugin e HEIC continuam pendentes, bem como layout Samsung HF14 definitivo; **não publicar como release nem declarar homologada** até resolver ponte e validação.
- [ ] Distribuição permanece: ZIP manual no Spresenter; Samsung permanece em HF13 com futuro OTA via GitHub. O manifesto `updates/plugin-test.json` continua anunciando 0.4.53 enquanto 0.4.56 não é publicado.

## Plugin 0.4.55 — botão instalar condicionado ao manifesto (03/12/2026)
- [x] Criada candidata plugin `0.4.55` a partir da `0.4.54` instalada pelo usuário. Corrigido bug de UX: `Instalar atualização` estava clicável mesmo quando a versão instalada 0.4.54 era superior à versão do GitHub 0.4.53.
- [x] Agora `Instalar atualização` e `Baixar ZIP pelo GitHub` só habilitam se o manifesto válido anunciar versão superior (`available`) e não houver verificação em andamento. Ao perder disponibilidade, assistente fecha e arquivo verificado é invalidado; chamada manual do assistente com botão indisponível também é bloqueada.
- [x] Informações e rótulos simplificados; ZIP raiz `manifest.json` + `dist/`, JS passou em `node --check`, CRC íntegro. SHA256 `4248fdaa50f1a9be66ed7649466f9371223957f5967c1bd1f87ed1d98aaec2aa`, 120984 bytes.
- [ ] Validar no Spresenter 0.4.55: canal atual ainda 0.4.53, botões de baixar/instalar desabilitados; numa release futura superior ambos são habilitados; confirmar fallback/importação. **Ainda não publicado no GitHub; não é a HF14 integrada final**.
- [ ] Aba Controles Remotos, comandos unificados nos cards e download de mídias permanecem pendentes; Samsung HF13 não deve receber mudanças automáticas por esta revisão parcial.

## Plugin 0.4.54 — botão Instalar atualização assistido (03/12/2026)
- [x] Gerado candidato **plugin 0.4.54** com botão `Instalar atualização` no painel de Personalização → Versão e atualizações. O botão abre assistente para selecionar o ZIP do GitHub, compara tamanho e SHA-256 com `updates/plugin-test.json` e orienta importação pelo gerenciador nativo do Spresenter. Informa explicitamente que **não houve instalação automática nem confirmação** antes de reabrir a interface.
- [x] ZIP na raiz com `manifest.json` e `dist/`, testado com ZIP CRC e `node --check`; SHA256 `cc45d511b7ae0603a220d8f21a14a761394bdabfbd7892ea5b79a1fbf9b36428`; 120835 bytes.
- [ ] Testar no WebView real do Spresenter se `crypto.subtle` e `File.arrayBuffer()` funcionam. Se não, habilitar validação por ponte verificada no PC com confirmação, sem indicar falso sucesso.
- [ ] **Instalação de plugin em um clique real não demonstrada:** não se deve alterar a pasta do plugin em execução ou anunciar sucesso sem API oficial de importação/atualização. Investigar capacidade nativa e preparar fallback assistido.
- [ ] Candidato 0.4.54 **não publicado no GitHub nem instalado**; manifesto continua anunciando 0.4.53. Testar localmente primeiro. Não confundir com HF14 integrada ainda pendente (controles remotos, cards, download mídia).

## Plugin 0.4.53 — corrigido ZIP na release e manifesto (03/12/2026)
- [x] PowerShell `gh release upload` retornou `Successfully uploaded 1 asset`; erro seguinte de `jq` ocorreu apenas ao tentar exibir dados da release, não durante upload.
- [x] ZIP corrigido disponível localmente com `manifest.json` e `dist/` na raiz; tamanho **118479 bytes** e SHA256 **117875523c7c5b67950e40c4a413bf64b4f6641d3ee3b743acbcc82df42eea7e**, verificados localmente.
- [x] Manifesto `updates/plugin-test.json` atualizado para asset `StageCompanion-Plugin-0.4.53-HF14-IMPORTACAO-CORRIGIDA.zip`, SHA e bytes; commit `f105b4bab584befa308d93ada65f8df9487d79c3`.
- [ ] Testar no plugin 0.4.52 o botão `Verificar GitHub` seguido de `Baixar ZIP verificado`; conferir importação manual no Spresenter e reiniciar plugin. O digest remoto do asset ainda não foi consultado independentemente; upload informado pelo comando.
- [ ] Corrigir futuramente a expressão PowerShell `--jq` usando argumentos seguros/JSON integral; não repetir upload do mesmo asset sem necessidade.

## Plugin 0.4.52 → 0.4.53: erro ZIP incompleto (03/12/2026)
- [x] Captura mostra consulta GitHub correta (instalado 0.4.52, disponível 0.4.53), porém downloader legado do **plugin 0.4.52 via EXE** falha com `ZIP incompleto: manifest.json, dist/code.js ou dist/ui/index.html ausente`.
- [x] Inspeção da release local 0.4.53 revelou estrutura com prefixo `plugin/`: `plugin/manifest.json`, `plugin/dist/code.js`, `plugin/dist/ui/index.html`. O validador legado exige esses caminhos **na raiz**, explicando o erro.
- [x] Gerado pacote corrigido de importação manual **0.4.53** com `manifest.json` e `dist/` na raiz. SHA256 `117875523c7c5b67950e40c4a413bf64b4f6641d3ee3b743acbcc82df42eea7e`; 118479 bytes. Conteúdo JS inalterado, integridade ZIP validada; **Spresenter real ainda não testado**.
- [x] Gerado publicador PowerShell para enviar ZIP corrigido como **novo asset** na release 0.4.53 existente; precisa ser executado no PC com gh autenticado. **Manifesto plugin-test.json continua apontando para ZIP antigo até novo upload e atualização confirmada.**
- [ ] Depois de confirmar novo asset no GitHub, atualizar `updates/plugin-test.json` para URL/SHA/tamanho do ZIP corrigido, testar download pela versão 0.4.52 (EXE) e atualização direta 0.4.53.
- [ ] Ajustar posteriormente o downloader EXE para aceitar com segurança ZIP com um único prefixo de pasta `plugin/` e normalizar estrutura, evitando regressão nas releases futuras.

## Plugin 0.4.53 — release publicada e anúncio no GitHub (03/12/2026)
- [x] Release `plugin-0.4.53-hf14-github-test` publicada via `gh` no computador do operador; ZIP `StageCompanion-Plugin-0.4.53-HF14-GITHUB-DIRETO-TESTE.zip` com 119031 bytes, SHA256 `2d1cefc546757a5e99758483809881deb82f582047ad383b2cdb7325b6d4f402`.
- [x] `updates/plugin-test.json` atualizado para `version: 0.4.53`, URL oficial, SHA e bytes, mantendo canal `plugin-test` e `state: available` (commit `38a08a3b19c5a24bbdd2c6ba09396675a973d539`).
- [ ] Testar no Spresenter o painel de `Versão e atualizações`: consulta direta ao GitHub, comparação correta, download do ZIP e instalação manual.
- [ ] Plugin 0.4.53 é candidata parcial para **atualizador**, não contém ainda a aba Controles Remotos, os comandos unificados nos cards nem a correção de download HEIC. Não declarar HF14 completa.
- [ ] Plugin/EXE nos dois PCs e Samsung não foram alterados pela atualização do manifesto. Samsung segue em HF13 até candidata integrada publicada e instalada.

## HF14 — atualização manual do plugin pelo próprio GitHub (03/12/2026)
- [x] Criado plugin candidato **0.4.53** derivado da candidata 0.4.52 para baixar release oficial do GitHub diretamente na UI, **sem EXE**. Versão instalada e disponível no manifesto `updates/plugin-test.json` e SHA-256 publicados são exibidos.
- [x] Botão **Baixar ZIP pelo GitHub** só libera quando release publicada tem versão superior à instalada, state `available`, URL no repositório correto e SHA256 com 64 caracteres hex. Download direto abre release no navegador; SHA exibido para conferência **manual**, não valida bytes automaticamente.
- [x] Sintaxe JS e integridade ZIP validadas. SHA256 ZIP candidato `2d1cefc546757a5e99758483809881deb82f582047ad383b2cdb7325b6d4f402`. Documentação `docs/HF14-PLUGIN-GITHUB-DIRETO.md`.
- [ ] **Publicar release real** `plugin-0.4.53-hf14-github-test` (ZIP) via GitHub CLI do operador; apenas depois atualizar `updates/plugin-test.json` com o SHA real, URL e bytes.
- [ ] Testar UX GitHub direto/importação manual no plugin nos dois PCs, depois integrar à versão completa HF14 com aba `Controles Remotos`, comandos nos cards e download mídia.
- [ ] Não confundir publicação de ZIP/plugin com atualização automática do Samsung. HF13 Samsung continua instalada.

## HF14 plugin — comandos no card e aba Controles Remotos (03/12/2026)
- [ ] No plugin, colocar **▶ Play / ⏸ Pausar em botão único com status confirmado do receptor**, **■ Parar** e **↤ Início** em cada card YouTube/Playback; preservar autorização, ACK, falhas e controle de card de faixa ativa. Evitar mostrar Pausar em card de música diferente.
- [ ] Retirar `Copiar link` dos cards; manter `Abrir`, `Editar` e `Compartilhar` (compartilhamento nativo ou cópia como fallback).
- [ ] Criar aba **Controles Remotos**, ao lado de `Chat / Links`, compatível com ordenação/persistência das abas personalizadas do plugin, com seções distintas **Receptor Playback (PC)** e **Controles remotos (celulares)**.
- [ ] Mover a geração/exibição dos códigos de pareamento e barra de status do receptor **para a nova aba**; remover da área superior Chat/Links, preservando comandos necessários apenas nos cards.
- [ ] Gerar código de receptor e código de controlador via endpoints distintos do Samsung HF13 (validade real 600s, relógio, copiar, renovar, expiração e feedback); código do segundo celular não pode substituir receptor ativo.
- [ ] Lista de dispositivos conectados com identificação do papel, estado de conexão, última atividade e **desvincular controle individualmente** mediante confirmação.
- [ ] Não divulgar código/token administrativo nem chave externa Spresenter na PWA; a geração/gestão é tarefa do operador autenticado.
- [ ] Testar primeiro no plugin candidato, depois instalar **manualmente nos dois PCs**; Samsung via GitHub/OTA separadamente. Não alterar Setlist, Harpa, Oportunidade ou visitantes; manter HF13 até validação integrada.
- [ ] Captura do plugin revela atualmente `PC Playback - pausado`, botões `Vincular`, Play, Pausar, menu de opções e -10/+10/Início no topo, além de card com `Copiar link`, `Abrir`, `Editar`, `Play`. Nova UI deve retirar duplicidade.

## HF14 — plugin exibe versão instalada e publicação GitHub (03/12/2026)
- [x] Localizado no plugin `dist/ui/index.html` o texto desatualizado `v0.4.49`, apesar de o pacote de pareamento já ser `0.4.51`; localizado `stage-updates-hf4.js`, que dependia de EXE para verificar release.
- [x] Gerado plugin **0.4.52 HF14 candidato**: mostra `v0.4.52` no cabeçalho e painel `Personalização → Versão e atualizações`, com versão instalada, versão anunciada por `updates/plugin-test.json`, badge de estado e canal TESTES. Consulta direta ao manifesto read-only, sem token.
- [x] Comparação semântica de versões: só habilita `Baixar ZIP verificado` se a versão no GitHub for **superior** à local. A versão publicamente anunciada no manifesto hoje continua `0.4.50 HF8`: não anunciar falso update para `0.4.52`.
- [x] Download mantém ponte autenticada do EXE com SHA-256 e instalação **manual** no Spresenter. Nenhuma atualização automática do plugin. Sintaxe de três JS validada e ZIP criado.
- [ ] Validar painel no Spresenter em ambos PCs e atualização de anúncio depois que nova release **real** for publicada em `updates/plugin-test.json`; evitar substituir o canal estável por candidata não homologada.
- [ ] UI de canais ESTÁVEL/BETA/ALPHA depende de manifestos de release confiáveis para cada canal; por enquanto somente TESTES verificado.

## HF14 — desempenho: PC Playback carregando YouTube ao abrir PWA (02/12/2026)
- [ ] Relato: abrir a PWA no PC receptor Playback é lento porque a página ainda inicializa iframe/vídeo completo do YouTube, embora a operação da igreja exija sobretudo áudio.
- [ ] Separar **Chat/Links** (apenas mensagens, cartões leves e metadados/thumbnail) de **Tela do receptor**; não inicializar iframe/API YouTube durante o carregamento geral da PWA; criar o player sob demanda após pareamento confirmado e comando explícito de reprodução.
- [ ] Preservar o comportamento quando música está tocando: navegação/fechamento da aba não deve interromper inadvertidamente o áudio; implementar ciclo de vida e tela dedicada testados em dois PCs.
- [ ] YouTube IFrame API **não fornece modo somente áudio**. Não esconder/cortar player nem extrair stream de áudio de terceiros; manter incorporação visível conforme requisitos (viewport mínimo 200×200 e controles acessíveis), verificar políticas atuais.
- [ ] Para verdadeiro modo somente áudio, oferecer **fonte de áudio separada e autorizada** (MP3/M4A/OGG etc. disponibilizada legitimamente pelo operador), reproduzida via HTMLAudioElement com controle remoto, sem dependência de vídeo. YouTube permanece modo vídeo incorporado quando usado.
- [ ] Medir no PC: tempo de primeira renderização Chat/Links, network requests YouTube antes do Play, memória e CPU, tempo de início áudio após comando, estabilidade de Play/Pausar/Parar/Início e sincronismo com remotos.
- [ ] Integração plugin + Samsung: plugin ZIP manual, servidor pelo GitHub OTA; HF13 permanece instalada, HF14 parcial não foi publicada.

## HF14 — captura mobile: gerador remoto ausente, modal cobre identidade, HEIC e download plugin (02/12/2026)
- [ ] **Plugin 0.4.51:** candidata anterior corrige somente o sumiço do código **do receptor**, não implementa gerador específico de código **de controle remoto** no plugin. Implementar em `Playback → Dispositivos` via API HF13, com autenticação do operador, validade 600s, lista/expiração/revogação de dispositivos e garantia de que controladores não substituem receptor.
- [ ] **Captura PWA Android HF13:** opções `Nome e vínculo` cobrem o editor de identificação e o histórico; mudar para tela/modal próprio com navegação clara, garantindo que `Alterar identificação` feche as opções e dê foco ao editor, inclusive teclado Android.
- [ ] **HEIC/HEIF:** arquivo original baixa, mas navegador informa formato não suportado; construir pipeline de miniaturas JPEG/WebP com limites de memória, mime validado, preferencialmente no PC/EXE, sem apagar original; mostrar status de prévia/conversão.
- [ ] **Plugin falha para baixar imagem:** depurar botão/URL, autorização, sessão, retorno HTTP, nomes e tipos MIME, e ponte de download do Spresenter; botão `Baixar original` deve funcionar mesmo sem prévia HEIC. Instrumentar ACK/erros visíveis.
- [ ] **UX de controles remotos:** diferenciar receptor de controle, evitar `Receptor autorizado` simultâneo a `Pareamento necessário` sem contexto, e mostrar fluxo de vínculo sem códigos/tokens de administrador expostos.
- [ ] Entregar ZIP do plugin para atualização manual nos PCs e nova candidata Samsung via release GitHub/OTA. **Não publicar OTA HF14 nem prometer homologação** até finalizar os componentes integrados e testes (PC1/PC2 + celulares).

## HF14 — início integrado, candidatas sem publicação OTA (02/12/2026)
- [x] Inspecionada base real HF13 Samsung e snapshot plugin 0.4.50 do pacote `StageCompanion-CODIGO-PC-20261201-224651.zip`.
- [x] Identificado bug de plugin: `playbackPoll` executava `hidePairCode()` sempre que `j.online`, ocultando código para novo vínculo enquanto receptor anterior está online; prazo de UI era 180 s contra 600 s da HF13.
- [x] Gerado **plugin candidato 0.4.51** (somente `team-chat.js`, texto auxiliar do botão, `manifest.json`): preserva código enquanto válido, expiração derivada de `j.expires_seconds`. Sem mudanças em `dist/code.js`. ZIP e sintaxe JS validados.
- [x] Gerada **PWA HF14 candidata parcial** a partir da HF13: imagens com miniatura compacta e visualizador por toque; vídeos em modal com play voluntário e pausa ao fechar; HEIC/HEIF mostram aviso de conversão necessária e download original. Sem codec de conversão ainda. Python/JS/ZIP validados.
- [x] Documentação e metadados `docs/HF14-INTEGRACAO-PAREAMENTO-MIDIA-RASCUNHO.md` e `updates/candidates/hf14-integration-draft.json` publicados. Nenhum release binário/manifesto OTA atualizado, Samsung **permanece HF13**.
- [ ] Fase seguinte: migrar reprodução e pareamento do topo para visualizador/receptor dedicado preservando regras YouTube/áudio/autorizações; integrar múltiplos controles remotos com plugin; disponibilizar preview HEIC com processamento seguro (provavelmente PC); corrigir configurações responsivas.
- [ ] Validar com código atual do plugin realmente instalado; snapshot local 0.4.50 pode não corresponder à instalação atual. Não instalar pacote plugin sem compatibilidade e testes em ambos PCs.

## Próxima revisão — mídia compacta e Playback fora do topo (02/12/2026)
- [ ] Remover da parte superior do **Chat/Links** os painéis `PC Playback · Vídeo ativo`, iframe YouTube permanente e `Parear este computador com o operador`; transferir pareamento, gestão de receptores/controladores e revogação para tela dedicada `Configurações → Dispositivos e Playback`.
- [ ] Preservar áudio/vídeo do receptor, comandos e autorização; oferecer visualizador de vídeo próprio, que mantenha requisitos de visibilidade/interação do YouTube IFrame API. Não fazer player simplesmente invisível enquanto reproduz; testar também YouTube em navegador do PC.
- [ ] Card de **imagem** compacto: miniatura proporcional, carregamento sob demanda, visualizador com zoom, download e compartilhar. Não duplicar caixas e botões na mensagem.
- [ ] Card de **vídeo** compacto: capa gerada, duração quando disponível, abrir reprodução em visualizador próprio; manter mídia vinculada à pessoa/hino e não obrigar autoplay.
- [ ] Suporte a prévia: JPEG/JPG, PNG, WebP, GIF diretamente; AVIF quando suportado; HEIC/HEIF (e MOV quando possível) por transcodificação segura de cópia, preservando bytes originais. Testar HEIC 2.6 MB visto na captura de 02/12: atualmente exibe `Formato de imagem não suportado. Use Baixar arquivo.`
- [ ] Segurança e desempenho: validar MIME efetivo e tamanho, não executar conteúdo ativo (SVG/HTML) como imagem, sanitizar metadados e nome do arquivo, thumbnails cacheáveis com expiração/controle de acesso, limites de CPU/RAM do Samsung Android 5.1.1/Termux legacy; se transcodificação pesada, preferir EXE/plugin como processador e Samsung apenas servir miniatura.
- [ ] Consolidar o Chat/Links em histórico predominante com composer fixo; eliminar scroll aninhado e opções ocupando toda a tela; modal separado para mídia/configuração e painel de atualizações Samsung.
- [ ] Implementar coordenadamente com **plugin Spresenter**, não apenas no Samsung, preservando mensagens, Play/Pausar, Harpa, Oportunidade e sincronização entre dois PCs.
- **Status:** solicitadas e catalogadas; não implementadas nem homologadas em HF13.

## Próxima revisão — integração plugin + Samsung após HF13 (02/12/2026)
- [ ] **Mudar escopo:** integrar atualização coordenada do **plugin Spresenter** + Samsung/PWA (antes postergado), sem alterar o EXE local até validação de compatibilidade; manter HF13 instalada como ponto de rollback.
- [ ] Evidência desktop HF13: cabeçalho `PC Playback · Pareamento necessário` e `Receptor autorizado` simultâneos, com input de código de seis dígitos; rastrear divergência entre estado local/token do receptor e vínculo no plugin/servidor. Não presumir que o navegador segue autenticado apenas pela mensagem visual.
- [ ] Evidência mobile HF13: painel de opções sobreposto ainda obstrui histórico e compositor; substituir menu grande por tela curta/modal própria para gerenciar dispositivos e atualizações. Reduzir densidade, scroll interno e proporções em smartphone.
- [ ] Anexo `.heic` não é visualizado no navegador; avaliar prévia/conversão segura e opcional, mantendo download do original.
- [ ] Terceira imagem: painel oficial Spresenter `/pt/dashboard/api` mostra `Authorization: Bearer sp_live_...`, `X-Spresenter-Device`, `GET /api/v1` para descoberta de rotas; sem device, possibilidade de `207` agregado por máquina. Investigar viabilidade real e permissões com API nativa antes de usar; **não compartilhar nem incorporar chaves reais, não confundir com token administrativo Samsung ou token Playback**.
- [ ] Plugin passa a ser responsável por pareamento estável: receptor x controle remoto, emissão/expiração/cancelamento de códigos, autorização por dispositivo, listagem e revogação individuais, seleção de destino, ACK de comando e reconciliação de vínculo na PWA. Avaliar sincronização PC1/PC2 e compatibilidade com versões HF13.
- [ ] Teste: PC receptor + dois celulares remotos sem reset de estado; verificar transição de links, reinício e conexões; interfaces PC/celular. Não assumir múltiplos receptores simultâneos, pois HF13 backend tem receptor único.
- [ ] Na revisão conjunta, validar API Spresenter via documentação/autorização real antes de integrar e não tocar nos fluxos já estáveis de Setlist, Oportunidade, Harpa e visitantes.

## HF13 — instalada no Samsung; testes em campo pendentes (02/12/2026)
- [x] Operador realizou `--check`, que detectou HF13 sobre HF12 de SHA `6b91034916dd7e62f3372ee077f14183b35108968030c3061118bb15b5a477ab`.
- [x] Aplicou `--apply-now` às 20:48, download e backup em `$HOME/stage-auto-update/backups/server_before_HF13-20261202-204850.py`.
- [x] Atualizador retornou às 20:48:57 `[OK] HF13 instalada automaticamente e health confirmado`.
- [x] `/health` confirmou `"ok":true` e `"build":"mobile-r8-r18-6-rp1-hf13-remotes-ui-candidate"`. Este teste confirma deploy/restart/health, **não** a homologação funcional.
- [ ] Testar dois controles remotos simultâneos, sem derrubar o receptor único Playback.
- [ ] Testar tempo de exibição do código de pareamento, controle Play/Pausar, Parar e Início, revogação individual e retomada após reconexão.
- [ ] Testar responsividade, rolagem e painéis de configuração no celular e computador.
- [ ] Testar consulta de atualizações Samsung sem token, instalação apenas com autenticação administrativa e feedback.
- [ ] Regressão de Chat/Links, Harpa, Oportunidade e autorizações; plugin e EXE seguem sem alterações.

## HF13 — release e canal OTA promovidos (02/12/2026)
- [x] Usuário executou publicador corrigido e publicou release `pwa-hf13-samsung-test` com assets ZIP e `StageCompanion-Samsung-HF13-CANDIDATA.py` (SHA256 `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40`).
- [x] Consulta direta GitHub confirmou `updates/auto/channel.json` já promovido para `HF13`, com `previous_sha256=6b91034916dd7e62f3372ee077f14183b35108968030c3061118bb15b5a477ab` (HF12).
- [ ] Confirmar instalação no Samsung via `--status` e `/health`. Publicação/promoção não equivalem a instalação.
- [ ] Testar pareamento de múltiplos controles remotos e revogação, visibilidade do código, interface compacta mobile/desktop e consulta/instalação protegida pelo widget; preservar um único receptor Playback ativo.
- [ ] Manter backup HF12 e testar regressões do Playback, Chat/Links, Harpa e Oportunidade antes de homologar HF13.

## HF13 Samsung — candidata montada para campo (02/12/2026)
- [x] Gerada candidata HF13 Samsung/PWA a partir da HF12, SHA256 `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40` e build `mobile-r8-r18-6-rp1-hf13-remotes-ui-candidate`.
- [x] **Controles remotos múltiplos**: tokens de controle remoto individuais e persistentes; validação de dois controladores sobre mesmo receptor, sem assumir a saída de áudio/vídeo, revogação individual.
- [x] **Pareamento**: duração do código no servidor aumentada a 10min, código específico para controle remoto autorizado e relógio na PWA; o plugin poderá continuar ocultando seu código antes do prazo até ser atualizado.
- [x] **Layout**: opções em overlay, compositor e botões compactos; inspeção estática Chromium Android 390x844 e desktop 1280x800, iframe visível >=200px.
- [x] **Atualizações**: consulta de versão read-only sem credencial; instalar permanece com token PC e confirmação + OTA protegido. Segurança API testada localmente.
- [x] Sintaxe Python + 3 JS validada, testes de API isolados e pacotes ZIP íntegros. Documentação `docs/HF13-PWA-SAMSUNG-CANDIDATA.md` e manifesto candidato publicados.
- [ ] Publicar release binária HF13 somente quando pronto para permitir janela OTA; **HF12 permanece instalada**.
- [ ] Testes de campo HF13 em celulares reais (2 controladores, código, visual, YouTube, troca de comandos, versão/status, reprodução, chat, Harpa, Oportunidade), após instalação.
- [ ] **Ainda não há vários receptores Playback reproduzindo simultaneamente**; backend mantém receptor único ativo. Decidir e implementar suporte a múltiplos receptores só após arquitetura de seleção de destino, sem regressão.
- [ ] Plugin e EXE ainda não atualizados; planejar correção da duração visual do código no plugin.

## Pós-HF12 — pareamento múltiplo, layout e atualizações Samsung (02/12/2026)
- [ ] **Bug de vínculo:** ao já existir PC Playback vinculado, o código mostrado ao vincular outro dispositivo/controle remoto some rapidamente; identificar na implementação se há timer, troca de estado global, polling/status de receptor ou corrida de sincronização. Não inventar hipótese como diagnóstico confirmado. Código de pareamento com prazo explícito e relógio visível, independente por dispositivo; botão **Gerar novo código** e feedback de expiração/uso, sem reduzir autenticação.
- [ ] **Múltiplos dispositivos:** esclarecer e implementar papéis separados: receptor(es) de reprodução versus controladores remotos, lista de dispositivos autorizados com nome/status e gerenciamento individual. Não permitir que um controlador assuma Playback ou que 2 players reproduzam sem política explícita.
- [ ] **Layout responsive HF12:** no mobile o vídeo ocupa grande parcela da tela, controles/associações quebram em muitas linhas, opções expandidas escondem a conversa; no desktop há scrolls internos aninhados. Consolidar visual principal: barra compacta estado/controles, player visível e expansível de forma compatível com YouTube, histórico com rolagem principal e composição fixa.
- [ ] **Widget atualizações Samsung reprovado visual/usabilidade:** tela atual exige digitar token administrativo do PC e exibe `Acesso ou consulta falhou: unauthorized`; separar do menu público `Nome e vínculo`, exibir status sem pedir token repetidamente, autorização administrativa restrita e persistência apenas via sessão segura e temporária, instalação com confirmação, progresso e erro compreensível.
- [ ] **Segurança:** botão instalar não fica operacional para recepção/PWA pública sem credencial administrativa. Nunca colocar token do PC em JS público, localStorage, URL ou query string. Diferenciar erro de credencial e sem atualização; evitar instalação duplicada e manter backup + rollback.
- [ ] **Retestes:** validar pareamento do segundo receptor/controlador em paralelo, código visível até confirmar/expirar, interfaces desktop e smartphone, botão admin, controle Playback, edição/exclusão, Harpa e Oportunidade.
- **Status:** HF12 instalada com 7/8 critérios funcionais anteriores aprovados; novas falhas relatadas pelo usuário mediante capturas. Escopo prioritário Samsung/PWA; plugin e EXE não entram até a correção da PWA.

## HF12 — testes em campo: 7/8 aprovados (02/12/2026)
- [x] Play e Pausar unificados em um botão, alternando corretamente.
- [x] Parar e Início funcionam.
- [x] Painel Playback está mais compacto no celular.
- [x] Controles aparecem no celular quando receptor autorizado.
- [x] Botão `Instalar atualização` aparece em `Nome e vínculo → Atualizações Samsung` (somente visibilidade testada; não foi testada instalação pelo botão).
- [x] Harpa e Oportunidade de Louvor continuam funcionando.
- [x] Mensagens, edição, exclusão e compartilhamento funcionam.
- [ ] Chat/Links ter mais espaço **e** não apresentar rolagens internas desnecessárias: usuário marcou como "pendente ou com falha", sem detalhar qual comportamento; solicitar captura e distinguir não testado de reprovado.
- **Resultado:** HF12 instalada; 7/8 testes aprovados (87,5%). Manter componentes funcionais estáveis; correção de layout somente após diagnóstico. Sem alterações no plugin/EXE.
- [ ] Validar ação real do botão `Instalar atualização` no futuro com release disponível e autenticação administrativa, além do estado exibido quando não há atualização.

## HF12 Samsung — instalação e health confirmados (02/12/2026)
- [x] Operador executou `--check`: HF12 detectada com base ativa HF11 (SHA `686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243`).
- [x] Operador executou `--apply-now` em 02/12/2026 às 06:42; download e instalação concluídos, backup HF11 `$HOME/stage-auto-update/backups/server_before_HF12-20261202-064233.py`.
- [x] Termux reportou `[OK] HF12 instalada automaticamente e health confirmado` às 06:42:40. `/health` retornou `ok:true`, build `mobile-r8-r18-6-rp1-hf12-rc1-hf12-ota-responsive-candidate`.
- [ ] **Homologação funcional/visual pendente:** Play/Pausar único e estado real, responsividade do player, autorização, card YouTube, edição/exclusão, Harpa, Oportunidade.
- [ ] **Botão Instalar atualização:** verificar visibilidade no painel, autenticação de PC, confirmação, feedback, bloqueio para PWA pública e ação em próxima release. Não declarar testado em campo.
- [ ] Instalação sem intervenção na janela programada ainda não foi demonstrada; nesta revisão houve `--apply-now`. Plugin/EXE não alterados.

## HF12 — release e canal OTA confirmados (02/12/2026)
- [x] Usuário publicou release `pwa-hf12-samsung-test` com asset `StageCompanion-Samsung-HF12-CANDIDATA.py` e SHA256 `6b91034916dd7e62f3372ee077f14183b35108968030c3061118bb15b5a477ab`.
- [x] Consulta direta ao GitHub confirmou `updates/auto/channel.json` promovido automaticamente para `HF12`, com `previous_sha256=686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243` (HF11).
- [ ] Confirmar aplicação no Samsung por `--status` e `/health`: publicação e promoção não comprovam instalação.
- [ ] Testar HF12 em celular e PC (Play/Pausar único, player responsivo, controles, atualização pelo painel administrativo, autorização, regressões).
- [ ] Verificar janela OTA autônoma 03h–05h ou executar `--apply-now` explicitamente em manutenção; plugin/EXE seguem inalterados.

## HF12 Samsung — pacote candidato gerado, publicação pendente (02/12/2026)
- [x] HF12 candidata gerada offline a partir da HF11 instalada (SHA base `686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243`).
- [x] SHA HF12 Python: `6b91034916dd7e62f3372ee077f14183b35108968030c3061118bb15b5a477ab`. Build `mobile-r8-r18-6-rp1-hf12-rc1-hf12-ota-responsive-candidate`.
- [x] Play/Pausar unificado com estado confirmado de `/api/playback/local-status`; Parar e Início preservados. Botões visíveis pelo token pareado mesmo quando nome da pessoa não contém Playback, preservada a validação do servidor.
- [x] Player YouTube incorporado visualmente menor, iframe com área mínima 200px, redução de scroll interno; clipe e composer compactos no mobile.
- [x] Botão **Instalar atualização** em `⚙ Nome e vínculo → Atualizações Samsung`, autenticado por token de PC inserido pelo operador e não armazenado, com confirmação e ACK. Usa `stage-auto-update.sh --apply-now`; status e verificação também no painel.
- [x] Sintaxe Python e 3 scripts JS, 9 testes HTTP local e integridade de ZIP passaram.
- [x] Metadados e documentação HF12 publicados no GitHub, **não** release binária; HF11 segue instalada no Samsung.
- [ ] Publicar asset HF12 via GitHub CLI em release `pwa-hf12-samsung-test`; só então GitHub Actions promoverá o canal OTA e o Samsung poderá atualizar automaticamente.
- [ ] Fazer testes visuais em navegadores reais celular/PC, verificar autoplay autorizado, Play/Pausar alternável, botão admin, edição/exclusão, Harpa e Oportunidade; sem modificar plugin ou EXE antes da homologação.

## HF12 — Play/Pausar em botão único (02/12/2026)
- [ ] Na PWA Samsung, **substituir botões Play e Pausar separados por um único botão de transporte iOS alternável**: `▶ Play` quando parado/pausado e `Ⅱ Pausar` enquanto reproduz.
- [ ] O estado deve vir do **receptor Playback autenticado** (estado confirmado por API/evento), não apenas alternar visualmente ao clicar ou confiar no nome/identidade local; lidar com Play/Pausar vindo de outro dispositivo e falhas de ACK.
- [ ] Permanecem `■ Parar` e `↤ Início`; remover -10/+10 e Copiar link; controles só no receptor autorizado.
- [ ] Para playback em andamento, cada card de mensagem deve refletir se é a mídia ativa antes de mostrar ícone Pausar; card de outra música permanece em Play.
- [ ] Preservar o botão de **Instalar atualização** no painel administrativo do Samsung, com confirmação explícita, autenticação administrativa real, estado/progresso e uso do atualizador OTA existente; nunca disponibilizar ação destrutiva à PWA de recepção.
- [ ] HF12 também corrige o tamanho do iframe no mobile, rolagem aninhada e composer/clipe; sem alterações no plugin/EXE por enquanto.

## HF11 — comparação desktop x celular (02/12/2026)
- [x] Nova captura desktop Edge da PWA HF11: controles Play/Pausar/Parar/Início em estilo iOS **aparecem corretamente** no card Playback, além de Abrir/Editar vínculo/Compartilhar.
- [x] Comparando com screenshot Android Chrome anterior: no celular tais controles não aparecem no mesmo card, apesar de a UI indicar `Receptor autorizado`; conferir quebra responsiva, estado de identidade e condição de exibição antes de declarar bug do controle.
- [ ] Em desktop há duas áreas de rolagem internas (player YouTube e chat), painel de vídeo alto e desperdício vertical.
- [ ] Priorizar HF12 de PWA Samsung: layout responsivo para smartphone e desktop, cabeçalho Playback menor, botões acessíveis no celular, menos rolagem aninhada, composer compacto sem comprometer clique e animação do clipe.
- [ ] Conservar autorização de controle exclusivamente no receptor e player YouTube com apresentação compatível com o serviço; não alterar plugin/EXE até encerrar a PWA.

## HF11 — evidência visual no celular e ajustes HF12 (02/12/2026)
- [x] Captura real da PWA HF11 em Chrome Android recebida e analisada. Os 6 testes funcionais anteriormente aprovados permanecem registrados.
- [ ] **Reprovado visual:** o painel `PC Playback · Vídeo ativo` ainda ocupa grande parte da altura do celular, incluindo aviso `Áudio e vídeo ativados` e iframe grande com rolagem interna; não cumpre objetivo de liberar espaço para Chat/Links.
- [ ] **Reprovado visual:** card YouTube mostra `Abrir`, `Editar`, `Compartilhar`, mas não apresenta os botões Play/Pausar/Parar/Início estilo iOS na captura do receptor autorizado.
- [ ] **Ajuste extra HF12:** reduzir área do clipe animado e campo de composição, preservando toque/acessibilidade e animação.
- [ ] HF12 Samsung/PWA: barra de estado compacta; receptor com vídeo recolhível *sem ocultar indevidamente o iframe durante reprodução*; controles iOS visíveis somente ao receptor autorizado; altura adaptada a telas estreitas; rolagem única do histórico. Preservar funções HF11 (reprodução, início 0:00, auth, editar/excluir, Harpa e Oportunidade).
- **Status:** HF11 instalada com sucesso, **6/8 testes**: dois critérios visuais não aprovados. Não homologar integralmente ainda. Plugin e EXE continuam fora do escopo.

## HF11 — testes em campo: 6/8 aprovados (02/12/2026)
- [x] Removidos os controles Copiar link, -10s e +10s.
- [x] Comando Início retorna o Playback para 0:00.
- [x] Reprodução de áudio e vídeo permanece funcional.
- [x] Desativar receptor encontrado dentro de Nome e vínculo.
- [x] Mensagens, edição, exclusão e compartilhamento funcionam.
- [x] Harpa e Oportunidade de Louvor funcionam normalmente.
- [ ] Validar visualmente se painel Playback ficou compacto e liberou espaço para Chat/Links.
- [ ] Validar acabamento e estados visuais iOS de Play, Pausar, Parar e Início.
- **Resultado:** 6/8 aprovados (75%); HF11 ainda não homologada completamente. Manter HF10 como referência e rollback; plugin/EXE não entram nesta etapa.

## HF11 Samsung instalada e health validado (02/12/2026)
- [x] Usuário executou `bash "$HOME/stage-auto-update/stage-auto-update.sh" --apply-now`; monitor baixou release HF11 do GitHub, verificou hash, criou backup `$HOME/stage-auto-update/backups/server_before_HF11-20261202-005503.py`, reiniciou e confirmou health às 00:55:09 (saída do Termux).
- [x] `GET http://127.0.0.1:8080/health` retornou `"ok": true` e build `mobile-r8-r18-6-rp1-hf12-rc1-hf11-ios-playback-candidate`.
- [x] Fluxo GitHub release → promoção do manifesto → detecção pelo monitor → instalação `--apply-now` → backup → reinício → health validado.
- [ ] Execução realmente autônoma em janela noturna ainda não testada: nesta validação houve comando manual `--apply-now`.
- [ ] Homologação visual e funcional HF11 PWA (iOS buttons, Play/Pause/Stop/Inicio, remover Copiar link/-10/+10, edição, chat/links, anexos, Harpa e lista) ainda pendente.
- [ ] Manter HF10 como rollback disponível; não atualizar plugin/EXE antes de homologação Samsung.

## HF11 — publicação e promoção OTA confirmadas (02/12/2026)
- [x] Release `pwa-hf11-samsung-test` publicada; asset `StageCompanion-Samsung-HF11-CANDIDATA.py` registrado com SHA256 `686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243`.
- [x] GitHub Actions promoveu `updates/auto/channel.json` para `version: HF11`, `previous_sha256: 315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`, `build: mobile-r8-r18-6-rp1-hf12-rc1-hf11-ios-playback-candidate`.
- [ ] Confirmar instalação automatizada no Samsung pela saída `--status` e `curl http://127.0.0.1:8080/health`; publicação e promoção **não comprovam instalação**.
- [ ] Testar HF11 em campo (Playback / Início / pausa / fim, interfaces, autorização, regressões HF10), antes de homologar.

## HF11 PWA Samsung — candidata preparada offline (02/12/2026)
- [x] Base HF10 homologada `315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`; candidata HF11 `686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243` (gerada offline, **não instalada**).
- [x] Implementados na candidata: controles PWA Play/Pausar/Parar/Início estilo iOS, remoção de Copiar link e -10/+10, status Playback compacto, Desativar dentro da engrenagem e API local-control com comando restart autorizado.
- [x] Python e 3 scripts JS passaram sintaxe; 16 verificações offline de autoria HF10 e asserções do contrato transport passaram; ZIP candidato íntegro.
- [x] Publicados metadados `updates/candidates/hf11-pwa-samsung.json` e instruções `docs/HF11-PWA-SAMSUNG-PLANO-E-TESTES.md`.
- [ ] Publicar os binários na release `pwa-hf11-samsung-test` com GitHub CLI autenticado; **não** habilitar OTA antecipadamente; observar workflow de promoção.
- [ ] Testar aplicação automática OTA durante janela e confirmar `/health`, Playback completo (Início, Parar, Pausar), edição/exclusão, Harpa, sincronização e controles somente no receptor autenticado. Somente então homologar.
- [ ] Plugin e EXE fora do escopo desta revisão.

## Ativação do monitor OTA Samsung confirmada (02/12/2026)
- [x] Usuário executou `INSTALAR-ATUALIZADOR.sh` no Samsung; retorno `[OK] Termux:Boot configurado` e `[OK] Monitor iniciado; HF10 nao foi reinstalada`.
- [x] `--status` confirmou SHA ativo HF10 `315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`, leitura de canal HF10 e `[OK] HF10 ja instalada; nenhuma acao`.
- [x] Daemon iniciou com consulta a cada 15 min e janela 03:00–04:59 `America/Sao_Paulo`.
- [ ] Validar monitor vivo após 15 minutos, Termux:Boot em reinicialização real e ciclo ponta a ponta de nova release HF11 com backup e health.
- [ ] Publicação binária HF11 ainda exige processo de release; a promoção do manifesto via GitHub Actions precisa ser confirmada em execução real.
- [ ] Próximo escopo antes do plugin: HF11 Samsung/PWA pública (Playback compacto e botões estilo iOS, sem -10/+10, remover copiar link).

## Atualização sob demanda pelo widget do plugin — requisito (02/12/2026)
- [ ] Adicionar ao widget de atualizações do **plugin/operador** botões **Verificar atualizações** e **Instalar agora** (além do modo de instalação automática do Samsung).
- [ ] O widget exibe versão instalada, última versão no canal GitHub, integridade, status do download, backup, reinício e resultado (ACK de sucesso/falha), sem falso sucesso.
- [ ] Instalação manual com confirmação explícita e aviso de interrupção; instalação automática respeita janela 03h–05h Brasil.
- [ ] Implementar comando autenticado servidor→atualizador por ponte administrativa restrita ao plugin/EXE; **não** autorizar operações apenas com sessão QR/PWA pública ou nome Playback. Proteger contra CSRF, repetição e múltiplos cliques.
- [ ] Reutilizar SHA-256, backup/rollback, lock do instalador e checagem /health no Termux; evitar alterações nos controles de louvor, Harpa e Playback.
- [ ] Testar primeiro em candidata sem modificar HF10 homologada. Ação de botão ainda não conectada ao servidor; não declarar instalado.

## Atualizacao automatica Samsung — infraestrutura no GitHub (02/12/2026)
- [x] Publicados `updates/auto/channel.json` (HF10 homologada), `updates/auto/stage-auto-update.sh`, `updates/auto/INSTALAR-ATUALIZADOR.sh` e `.github/workflows/promote-samsung-release.yml`.
- [x] Documentado processo e limitações em `docs/ATUALIZACAO-AUTOMATICA-SAMSUNG.md`.
- [ ] Executar **instalação única** do monitor no Termux e confirmar `--status` e processo ativo. A infraestrutura GitHub sozinha não prova que o Samsung está observando o canal.
- [ ] Validar na próxima release HF11: GitHub Actions promove automaticamente o manifesto e Samsung instala em janela 03:00–04:59 (BRT), com backup e rollback.
- [ ] A publicação do asset binário pelo GitHub ainda não é automatizada a partir do código-fonte; implementar pipeline separado antes de prometer zero intervenção de ponta a ponta.
- [ ] Exige validação de permissões do GitHub Actions e do Termux:Boot em reinicialização real. Não alterar a HF10 atual até próxima release validada.

## HF10 Samsung — homologação funcional em campo (02/12/2026)
- [x] HF10 instalada no Samsung; `/health` confirmou `mobile-r8-r18-6-rp1-hf12-rc1-hf10-edit-compact-candidate`; backup HF9 preservado em `$HOME/stage-hf10-backups/stage_server_0_6B-before-hf10-20261202-001123.py`.
- [x] Usuário confirmou **7 de 7 testes funcionais aprovados, sem falhas relatadas**: (1) editar mensagem própria; (2) salvar edição com sincronização; (3) excluir mensagem própria; (4) restringir edição e exclusão por autoria; (5) vínculo simplificado apenas por nome; (6) configurações organizadas na engrenagem; (7) preservar funções da HF9.
- [x] Considerar a HF10 **referência funcional homologada para a PWA pública** nas áreas avaliadas; não regredir permissões de autoria, vinculação, Harpa ou controles Playback.
- [ ] **Ainda não homologado globalmente**: PWA local do EXE, plugin nos dois PCs em simultâneo, mídia/anexos e demais funcionalidades fora dos sete testes.
- [ ] Antes da próxima atualização, comparar com release experimental `pwa-hf10-samsung-test` e manter rollback para HF9 e backup da HF10.

## HF10 Samsung — instalada, aguardando testes funcionais (02/12/2026)
- [x] Release experimental `pwa-hf10-samsung-test` publicada com ZIP e Python, SHA-256 Python `315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`.
- [x] Instalador via GitHub `--check` reconheceu HF9, validou hash e sintaxe; `--apply` instalou HF10 e reiniciou normalmente.
- [x] `/health` local: `mobile-r8-r18-6-rp1-hf12-rc1-hf10-edit-compact-candidate`, `ok:true`; Nginx e SSH ativos.
- [x] Backup HF9 criado: `$HOME/stage-hf10-backups/stage_server_0_6B-before-hf10-20261202-001123.py`.
- [ ] Testar em campo: edição na caixa principal, menus apenas nomes, configurações na engrenagem, editar/excluir próprias mensagens e restrições de autoria.
- [ ] Regressão: Harpa, Playback, chat, PWA pública, dois PCs, anexos, PWA local; não confundir health OK com homologação funcional.

## HF9 Samsung — homologação funcional em campo (01/12/2026)
- [x] Release de testes `pwa-hf9-samsung-test` publicada com ZIP e Python e SHA-256 verificados; instalador GitHub `updates/installers/instalar-hf9-samsung.sh` executado com `--check` e `--apply`.
- [x] Samsung reiniciado e `/health` confirmou `mobile-r8-r18-6-rp1-hf12-rc1-hf9-candidate`; backup HF8 preservado em `$HOME/stage-hf9-backups/stage_server_0_6B-before-hf9-20261201-232641.py`.
- [x] **Teste de campo informado pelo usuário: 6 de 6 passaram**: PWA abre pelo endereço público; Chat/Links abre e mantém mensagens; Harpa reordena hinos sem mover o painel; Playback mantém vínculo ao fechar/reabrir; cards Play/Pause/Parar visíveis somente ao receptor autorizado; exclusão individual de mensagem própria sincroniza.
- [ ] Não extrapolar para homologação global: validação da PWA local no EXE, dois PCs simultâneos, mídia de arquivos e eventos especiais continua pendente.
- [ ] Preservar os comportamentos aprovados como teste obrigatório de regressão em futuras versões.


# Stage Companion — Checklist mestra de correções e melhorias
**Atualização:** 29/11/2026  
**Objetivo:** lista única de trabalho para plugin Spresenter, PWA pública/local, EXE Windows, servidores Android, Chat/Links, Setlist e retornos.  
**Legenda:** `[ ]` pendente/não homologado; `[x]` validado em campo no escopo indicado; `[~]` parcialmente implementado/precisa confirmar.  
**Regra:** checklist aprovada não é implementação. Nunca marcar corrigido apenas porque existe uma candidata ou documentação. Registrar versão/build, evidência, hash e dois-PCs em cada aceite.

## P0 — Segurança da instalação, sincronização e distribuição
- [ ] Inventariar versões **reais** em cada PC, EXE, PWA local, Samsung e Asus via /health/diagnósticos; distinguir versão instalada de canal publicado.
- [ ] Recuperar a **base-fonte HF8 Playback do Samsung**, confirmar hashes e comparar com HF7/HF5; não reconstruir sobre 08G-C3 histórico.
- [ ] Corrigir/testar `UnboundLocalError: now` de `do_POST` (HTTP 502, heartbeat interrompido) antes de reativar `updates/test.json`; verificar se HF5 permanece aplicado.
- [ ] Criar backup integral e rollback testável do servidor, dados, anexos, PWA e configurações antes de qualquer atualização.
- [ ] Publicar uma **release candidata** com artefatos reais, SHA-256, instruções, changelog e rollback; só depois alterar manifesto de atualização.
- [ ] Atualizar **PWA pública e PWA local/EXE** separadamente; validar que ambas têm build correta (cache/service worker e feedback de atualização).
- [ ] Não atualizar Samsung e Asus simultaneamente; confirmar qual é principal/reserva. Migração Asus Android 9 como principal e Samsung Android 5.1.1 contingência **não presumida concluída**.
- [ ] Garantir autoridade única de escrita entre servidores; evitar snapshots antigos, concorrência, split-brain e comandos duplicados ao reconectar.

## P1 — Bugs confirmados em campo / prioridade imediata
- [ ] **Download de imagem no plugin:** foto capturada no PC Playback, enviada pela PWA, baixável pela PWA do PC1 mas **não** pelo plugin. Corrigir rota, bytes, nome, permissão, interface de salvar e mensagem de sucesso/erro.
- [ ] **Exclusão individual de foto/mensagem/card** em PWA/plugin: excluir de verdade, propagar aos dois PCs e servidor; registros não devem reaparecer após polling/snapshot/reinício; IDs estáveis + revisão/tombstone + confirmação no backend.
- [ ] **Hinos removidos pelo X reaparecem** em Oportunidade/Harpa quando há PCs/servidores conectados; corrigir conflito de versões sem excluir grupos/músicas errados.
- [ ] **Imagem da identidade da igreja oscila/some** na aba Personalização dos dois PCs; verificar persistência, replicação, URL/arquivo, cache e concorrência.
- [ ] **Cards playback sem Play/Pause/Parar** ou sem feedback real; implementar autorização, transmissão, ACK/timeout e estado sincronizado com o PC Playback.
- [ ] **Layout de Chat/Links e cards** ainda inadequado: compactar conforme protótipo aprovado e conferir desktop/celular.
- [ ] Corrigir visualização/download de anexos de vídeo, documentos e áudios; sem players involuntários ou arquivos inacessíveis.
- [ ] Corrigir PWA local desatualizada e botões de atualizar sem feedback; indicar versão, status, erro e rollback.
- [ ] Validar animação do clipe de anexar também no plugin (referência visual já discutida), sem atrapalhar uso rápido.
- [ ] Testar editar mensagem/link e reassociar pessoa/hino sem perder links ou criar duplicações.

## P0/P1 — Bug aberto: plugin não consegue atualizar pelo GitHub (29/11/2026)
- [ ] **FALHA CONFIRMADA PELO OPERADOR:** o plugin ainda não atualiza corretamente. Não considerar o atualizador funcional só porque o manifesto `updates/plugin-test.json` marca 0.4.50 HF8 Compacto como `available`.
- [ ] Identificar em **PC1 e PC Playback** versão/build instalada, botão utilizado, estado mostrado e logs: consulta do manifesto, comparação semântica da versão, URL do asset, download, validação SHA-256, importação/instalação no Spresenter e reinicialização/reabertura necessária.
- [ ] Separar estados visíveis: **Verificando → Atualização disponível → Baixando → Arquivo verificado → Pronto para instalar / Instalado → Reiniciar para ativar**. Em falha, indicar etapa e motivo; não mostrar sucesso sem conferir versão efetiva após reabertura.
- [ ] Verificar permissões e mecanismo suportado para instalação de plugin pelo Spresenter; quando importação automática não for suportada, oferecer download validado e instrução manual explícita, sem alegar instalação automática.
- [ ] Garantir botão de atualizar/sincronizar responsivo e sem travamento, requisições com timeout/retry, URL de release válida, cache/versão nova e rollback para versão anterior.
- [ ] Executar teste real de ponta a ponta nos dois PCs: nova release de teste publicada → detecção → download → hash → instalação/importação → reabertura → versão confirmada, sem perder configurações, Setlist, Chat/Links, Harpa ou retorno.
- [ ] Capturar log específico de atualização e resultado; até lá manter **status: bug aberto, causa ainda não confirmada**.

## P1 — Contrato final dos cards de playback e permissões
- [ ] Card mantém **capa/arte do álbum** para identificação visual; **não embute reprodução visual do vídeo**.
- [ ] Mostrar título, intérprete, origem/link, status, progresso/duração (quando disponíveis), erro e último controlador discreto.
- [ ] Preservar **Pessoa / Oportunidade associada** editável; vários hinos/links por pessoa e links sem associação.
- [ ] Comandos no card: Play, Pausar/Retomar, Parar/voltar ao início; abrir, editar, copiar link, excluir; baixar quando houver arquivo.
- [ ] Só **PC Playback** reproduz áudio/vídeo; plugin do PC Vídeo e EXE do PC Áudio podem **controlar** conforme permissão; PWA recepção/portaria **não pode comandar playback**, inclusive bloqueio server-side.
- [ ] Cadastro de link nunca inicia reprodução automática; trocar de aba não encerra player; nunca tocar em PCs não autorizados.
- [ ] Um único player persistente; esclarecer implementação PWA Playback versus EXE nativo (limitações de browser, YouTube e autoplay).
- [ ] Não confirmar Play/Pause apenas pelo clique; receber ACK e estado do player, expor offline/falha; deduplicar comandos, descartar comandos antigos.
- [ ] Manter biblioteca de playback independente do histórico; **Limpar conversa não apaga playbacks**; excluir card não apaga música nem grupo da Setlist.

## P1 — BUG DE CAMPO: vínculo Playback não persiste após fechar/reabrir a PWA (01/12/2026)
- [ ] **REPRODUZIDO:** no PC Fernanda, com plugin 0.4.50 HF8 e PWA HF8 Playback, Play/Pause/Retomar e retorno de estado funcionaram com a página aberta, porém ao fechar e reabrir a página a associação do dispositivo Playback desaparece.
- [ ] Inspecionar a implementação da identificação do receptor na PWA/servidor: persistência de device ID e autorização, storage (localStorage/IndexedDB/cookie), sessão expirada, API de registro/heartbeat, inicialização/recuperação e limpeza no unload/close.
- [ ] Restaurar associação do **mesmo dispositivo autorizado** após reabrir e reconectar, com estado consistente no plugin/EXE; **não persistir privilégios apenas por nome do dispositivo** e não expor tokens inseguros no navegador.
- [ ] Distinguir vínculo/seleção de receptor persistente de **desbloqueio de áudio/vídeo**, que pode exigir novo clique por sessão do navegador; nunca fazer autoplay ao reabrir.
- [x] **F5 no PC Fernanda:** usuário confirmou que o vínculo **permanece** ao atualizar manualmente a página; a autorização de áudio/vídeo precisa ser acionada novamente após recarregar. Não tratar automaticamente essa exigência do navegador como falha do vínculo.
- [x] **Fechar e reabrir a página:** usuário confirmou que o vínculo **não persiste**; bug permanece aberto.
- [ ] Testes restantes: reiniciar navegador e PC; perda e volta da rede; desativação explícita (deve realmente desvincular); múltiplas PWAs (não escolher receptor errado).
- [ ] Corrigir recuperação do vínculo após fechamento da aba, sem reproduzir automaticamente; manter o desbloqueio de áudio/vídeo por gesto do usuário quando necessário.
- [x] **TESTE DE CAMPO PC FERNANDA:** operador confirmou que **todos os comandos disponíveis de reprodução foram testados e funcionaram**, inclusive Parar, além de Play, Pause e Retomar. Escopo: ambiente de teste PC Fernanda, com a PWA aberta e vínculo ativo. **Não** implica aprovação da persistência do vínculo nem do teste entre computadores.
- [ ] Validar comando Parar e demais controles novamente após recuperação automática do vínculo, bem como PC1→PC Playback da igreja; não confundir teste de uma máquina com homologação multi-PC.

## P1 — PWA Playback e Chat/Links: layout final e exclusão própria (01/12/2026)
- [ ] **Evidência visual adicional (captura de 01/12):** cards PWA `Adolescentes / Meia Noite` e `Crianças / Destino ao céu` exibem capa e ações `Copiar link`, `Abrir`, `Editar`, `Compartilhar`, porém **não exibem Play/Pause/Parar nem X de exclusão**; cards grandes e espaço vertical excessivo. Verificar se a captura é de PWA Playback autorizada ou de perfil recepção antes de classificar a ausência dos controles como bug de permissão; implementar controle condicional corretamente, não por nome isolado. A captura também não demonstra autoria das mensagens: X só em mensagens próprias conforme identidade autorizada.

- [ ] **Controles Play/Pause na PWA condicionados ao perfil Playback:** mostrar os comandos locais Play, Pausar/Retomar (e Parar quando aplicável) **somente quando a PWA estiver cadastrada/ativada como receptor Playback** e o nome identificado contiver `Playback`, conforme convenção operacional. Em PWA de portaria/recepção comum, ocultar esses controles e bloquear suas rotas no backend. Nome sozinho não concede autorização: validar identidade, sessão e papel de receptor autorizado no servidor. Manter controles remotos do plugin/EXE disponíveis aos operadores autorizados; mostrar status real/ACK.

- [ ] **Receptor zero configuração após identificação inicial:** ao informar o nome da PWA Playback, iniciar registro/autorização inicial **segura** do dispositivo, gerar ID e credenciais internas individuais, armazenar de modo persistente apropriado, administrar renovação da sessão/credenciais, descoberta, heartbeat, reconexão e troca de tokens sem exigir colar códigos nem clicar em Vincular repetidamente. Nome é rótulo, nunca prova de autorização; permitir revogar/desvincular explicitamente, evitar assumir identidade de outro receptor com nome igual.
- [ ] **Áudio/vídeo:** aproveitar gesto voluntário de configuração para tentar desbloquear reprodução; respeitar restrições do navegador a autoplay com som. Após reiniciar/reabrir, vínculo deve voltar automaticamente mas pode ser necessário gesto pontual de liberação, mostrado em botão compacto somente quando exigido. Não prometer autoplay irrestrito, não reproduzir mídia ao reconectar.

- [ ] **Topo da PWA Playback excessivamente alto (evidência de captura 01/12):** substituir bloco `Playback neste navegador` + `Ativar áudio e vídeo neste PC` + `Desativar neste dispositivo` por **barra compacta de status** com identificador do receptor, conexão, estado de mídia e botão curto `Ativar áudio` somente quando necessário; mover `Desativar dispositivo` para menu/opções com confirmação. Minimizar altura, manter acessibilidade e feedback de erro; não quebrar desbloqueio por gesto nem vínculo já validado no F5. Não mover playback/controle para PWA de recepção.
- [ ] **PWA nova:** cards compactos com **capa do álbum**, música/intérprete, Pessoa/Oportunidade associada, status real, progresso quando disponível, Play/Pause/Retomar/Parar; sem apresentação de vídeo dentro dos cards ou painel visual de controle. Manter reprodutor subjacente tecnicamente compatível; verificar restrições de YouTube/iframe antes de ocultar vídeo.
- [ ] **Mensagem própria:** mostrar **X** discreto somente nas mensagens enviadas pela sessão/identidade autorizada desta PWA; exigir confirmação quando necessário; validar permissão **no servidor**, nunca confiar apenas na aparência ou no ID exibido.
- [ ] **Exclusão persistente:** após excluir mensagem própria, refletir na PWA, plugin e demais clientes; não reaparecer em polling, snapshot, reconexão ou reinício. Preservar biblioteca de playback e anexos ainda referenciados conforme política definida.
- [ ] **Layout responsivo** tanto na PWA pública Samsung quanto na PWA local do EXE; não confundir atualização de uma com outra. Revisar barra de envio compacta, botões acessíveis e feedback.
- [ ] **Persistência do vínculo:** F5 preserva vínculo (confirmado); fechar e reabrir página perde vínculo (bug). Corrigir identificação e recuperação segura sem autoplay; desbloqueio de áudio/vídeo após atualização pode exigir nova interação do navegador.
- [ ] Testar novamente todos os comandos após alterações de UI e verificar playback real no receptor vinculado; controles da portaria/recepção continuam proibidos.
- [ ] Validar no PC Fernanda e depois PC1 → PC Playback da igreja antes de homologar.

## P1 — Atualizador do plugin: descobertas comprovadas em 01/12/2026
- [x] Plugin **0.4.49** detecta a release **0.4.50 HF8 Compacto** no GitHub.
- [x] Download **pelo próprio plugin** existe em `%LOCALAPPDATA%\StageCompanion\updates\plugin-test\StageCompanion-Plugin-0.4.50-TESTE.zip`, conforme `Test-Path`.
- [x] SHA-256 desse arquivo **igual** ao manifesto: `99496d3076737f01dd7a754937f143383d7c7c75a36c6c476e4c18d755c33bb5`.
- [x] Diagnóstico externo Windows validou manifesto, download, 159761 bytes, SHA-256 e 20 entradas ZIP.
- [x] Script de **preparação assistida** validou ZIP e indicou importação manual; ainda **não instala** por conta própria.
- [x] Importação no Spresenter PC Fernanda: gerenciador mostra **0.4.50 em execução**; manifesto instalado declara `0.4.50` e HF8, interface `dist/ui/index.html` contém HF8/Playback.
- [x] `dist/code.js` ainda contém strings internas `0.4.49` / `HF12-RC1-CHAT-PLAY-HF7` em cabeçalho de diagnóstico e `PLUGIN_INIT`; diferenciar **manifesto/pacote** de **build do núcleo**, e corrigir apresentação confusa de versão.
- [ ] **Pendente:** atualizar/instalar dentro do fluxo do plugin com confirmação e método suportado, sem PowerShell/manual; backup/rollback e validação pós-reinício.
- [ ] **Pendente:** melhorar mensagens de status do atualizador; não tratar download como falha nem pacote instalado como código de núcleo atualizado.
- [ ] **Pendente:** comprovar atualização nos dois PCs e preservar as rotinas aprovadas da Setlist, Harpa, Chat/Links e retornos.

## P1 — Integração obrigatória: vínculo PWA Playback + comandos + novo layout
- [ ] **Vincular PWA Playback ao PC de reprodução correto:** cadastro/identificação do dispositivo, confirmação visual no plugin e EXE, persistência após reinício e reconexão, atualização de estado online/offline. Não confundir PC Playback com servidor principal ou computador controlador.
- [ ] **Selecionar/destinar PC Playback autorizado:** plugin PC Vídeo e EXE PC Áudio enviam comando ao mesmo dispositivo vinculado; PWA Portaria/Recepção não reproduz nem controla remotamente.
- [ ] **Play/Pause/Retomar/Parar de ponta a ponta:** interface → API autorizada → cliente Playback → player real → ACK/estado → sincronização de volta nos controladores. Não considerar botão local alterando badge como reprodução bem-sucedida.
- [ ] **Player persistente e único no PC Playback:** evitar áudio duplicado e início automático ao receber um link, trocar de aba ou reconectar; verificar restrições do navegador e necessidade do EXE.
- [ ] **Novo layout de card em PWA/plugin:** capa do álbum mantida, sem vídeo embutido; música, intérprete, Pessoa/Oportunidade associada, progresso/duração real quando disponíveis; status e comandos compactos. Abrir, editar, copiar link, excluir e baixar mídia se aplicável.
- [ ] **Associação persistente:** a pessoa/oportunidade selecionada continua correta nos dois PCs após atualizar/reiniciar; múltiplos hinos por pessoa preservados, sem apagar Setlist ao excluir card.
- [ ] **Sincronismo de comandos/estado:** último comando e estado compartilhados entre plugin, EXE e PWA Playback; conexão perdida deve mostrar falha/offline sem confirmação falsa, sem repetir comandos antigos após reconexão.
- [ ] **Teste cruzado de aceite:** PC Playback vinculado → tocar pelo plugin PC1 → áudio somente no PC Playback → pausar pelo EXE PC Áudio → status atualizar no plugin e PWA → parar → reiniciar/reconectar e confirmar mesmo vínculo e sem autoplay.
- [ ] **Publicação coordenada:** não lançar layout que apresenta controles operacionais sem backend/playback real e permissões habilitadas; disponibilizar versão candidata com rollback e documentação por componente.

## P2 — Chat/Links / UX da PWA e plugin
- [ ] Composer compacto com clipe (imagem, vídeo, áudio, documento), campo mensagem e enviar, sem formulário de tipo grande.
- [ ] Detectar links YouTube e permitir associá-los a participante/hino; manter botões abrir/editar/copiar com confirmação.
- [ ] Exclusão individual com X e confirmação apropriada; limpeza geral manual com confirmação, sincronizada; sem expiração automática; preservar links cadastrados.
- [ ] Miniaturas de imagens, downloads e botões acessíveis mesmo em celular; histórico ocupa área útil, sem cabeçalhos excessivos.
- [ ] Separar mídia da biblioteca em Imagens/Vídeos/Trilhas onde aplicável no plugin, com origem e identificação.
- [ ] Mostrar envio, recebimento, sincronização, conexão, download, erro/retry e atualização por feedback discreto.
- [ ] Manter opção de enviar sem associação; edição posterior e reatribuição sem perda de vínculo.

## Candidata HF9 PWA Samsung gerada offline (01/12/2026) — NÃO INSTALADA
- [~] Base real Samsung HF8 coletada do caminho `storage/downloads/stage_server_0_6B.py`; SHA-256 original `a8919e8efb8ca258a769c6e92442188150a3a453d72f597db3cc6cce26a0edff`.
- [~] Candidata HF9 **somente PWA/servidor Samsung** produzida nesta conversa, SHA-256 do Python `5db40998824520443e915b065903db232e0a4ca32766997af15e15d20d4f8d74` (arquivo de teste, **não publicado no GitHub nem instalado**).
- [x] Verificações estáticas offline: sintaxe Python, sintaxe JavaScript embutido, integridade ZIP, teste mock de autoria por HMAC, veto de exclusão por outro dispositivo, concorrência `edit_rev`, exclusão persistente em estado de chat.
- [~] Implementado no candidato: gesto de fechar Harpa limitado à alça; intenção Playback persistida ao fechar/reabrir; nome Playback abre configuração, mas pareamento inicial ainda seguro via operador; Play/Pause/Parar nos cards somente no receptor com token autorizado; botão X apenas em **novas** mensagens com prova de autoria da PWA pública.
- [ ] Testes reais com navegador/Termux e dois PCs; atualizações da PWA local/EXE, inicialização sem código e novo atualizador do plugin; não marcar como aprovados.
- [ ] Reprodutor YouTube ainda visível no receptor devido a limitações do player; **sem vídeo embutido nos cards**; não confundir compactação do topo com remoção do iframe de reprodução.

## P1 — BUG PWA Harpa Cristã: painel desliza durante reordenação (01/12/2026)
- [ ] **RELATO DE CAMPO:** após preencher a lista de hinos da Harpa na PWA, arrastar um hino para reordenar causa o deslocamento vertical indesejado do painel deslizante (sobe/desce), dificultando a operação.
- [ ] **Contrato de interação:** manter o painel fixo/aberto enquanto o usuário rola ou arrasta itens da lista; o gesto de arrastar um hino deve pertencer exclusivamente ao reordenador interno.
- [ ] **Fechamento intencional:** fechar apenas pelo botão explícito ou gesto de puxar para baixo **na alça superior** (não a partir do conteúdo/lista); durante drag de hino, desabilitar drag-to-dismiss da caixa.
- [ ] Revisar interceptação de eventos `pointer/touch`, `touch-action`, `overscroll-behavior` e disputa entre drag da lista e swipe-to-close em desktop e celular; proteger lista longa com rolagem interna.
- [ ] Confirmar persistência da nova ordem na PWA, plugin, retorno e ordem física da Setlist; preservar grupo único por pessoa e evitar duplicações/regressões.
- [ ] Validar gesto de reordenar, rolagem, fechamento por alça e botão X com 2, 10 e 30 hinos em smartphone e desktop.

## P2 — Oportunidade, Harpa, Setlist e retornos
- [x] **Referência funcional de campo 0.4.37 HF5-RC4-UI4-HF3:** múltiplos hinos da mesma pessoa em **uma pasta** e ordem física da Setlist seguindo reordenação; **preservar com regressão**.
- [x] Reordenação da Harpa e pisca vermelho configurável foram aprovados nos cenários documentados; não reescrever sem motivo.
- [ ] Após mudanças de sincronização, testar em **dois PCs**: 2+ hinos mesma pessoa, 1 grupo, ordem física, nome único no retorno, exclusão/edição, sem duplicados.
- [ ] Melhorar limpeza independente por área: retorno do pastor (avisos/veículos, visitantes, louvor, Harpa, banner) e RT Músicos (avisos/mensagens, estrobo); distinguir **retirar da tela** de **apagar lista/histórico**.
- [ ] Limpeza de retorno não deve excluir conteúdo da Setlist; ações destrutivas requerem confirmação.
- [ ] Conferir 'Retirar Harpa' em ambos retornos sem apagar fila/Setlist; reexibir corretamente.
- [ ] Validar tema RT Músicos: mais de uma estrofe/antecipação, Harpa compacta, mensagens independentes, timer e estrobo sem sobreposição.
- [ ] Melhorar UI do painel (cabeçalho compacto, posição dos avisos, centralizações e densidade), mantendo funcionamento de pastor/músicos.
- [ ] Revisar banner Seja Bem-Vindo sem regressão de propagação/apresentar/retirar/voltar.

## P2 — EXE, instalação em outro PC, descoberta e atualização
- [ ] Montar **pacote completo para PC limpo**: plugin, temas, EXE, PWA local, documentação, requisitos, configuração e rollback.
- [ ] EXE com aparência profissional, iniciar sem PowerShell, autostart, status de rede, logs úteis, botão sincronizar/reiniciar com feedback.
- [ ] EXE Biblioteca de Playbacks com pesquisa, origem, pessoa/hino; controle remoto e menu de bandeja; exibir dispositivos/papel/último contato.
- [ ] Descoberta de clientes e servidor local, conexão local sem internet, sem expor tokens na PWA; separar produção/teste.
- [ ] Atualizador pelo GitHub: release, SHA, progresso, notas, falha, rollback, sem interromper culto; PWA local sincronizada com versão EXE.
- [ ] Redundância entre EXEs como funcionalidade futura: eleição segura/quórum, failover, reconciliação, impedir dois líderes e duplo play.

## P3 — Compatibilidade e testes de reprodução
- [ ] Testar MP3, WAV PCM 16/24 bits, AAC/M4A, MP4 H.264/AAC; taxas 44.1/48/96 kHz onde relevante.
- [ ] Testar link YouTube (restrições da plataforma), mídia local e URL direta com mensagens de incompatibilidade.
- [ ] Testar avanço/retrocesso/posição/duração quando player permitir, parada/reinício e saída física de áudio no PC Playback.
- [ ] Testar quedas: internet, LAN, servidor principal, PC Playback offline, reconexão, navegador em segundo plano; sem autoplay acidental.

## Checklist de aceite de cada versão
- [ ] Backup + restore validado; identificar origem e hash de cada artefato.
- [ ] Sintaxe/JSON/integridade ZIP verificados; testes de API, auth e dados persistentes.
- [ ] PWA pública, PWA local, plugin em **PC1 e PC Playback**, EXE, /health e heartbeat.
- [ ] Enviar foto no PC Playback -> PWA -> baixar no plugin/PWA PC1; excluir em um cliente -> desaparecer de todos -> não reaparecer.
- [ ] Card com capa, pessoa/oportunidade, controles e confirmação do player; som só no PC Playback.
- [ ] Dois hinos de uma pessoa -> um grupo, ordem Setlist correta, retornos íntegros; X não ressuscita.
- [ ] Personalização com foto consistente em ambos PCs após reinícios.
- [ ] Publicação GitHub com asset efetivamente baixável, hash compatível e manifesto correto; rollback documentado.
- [ ] Resultado de campo registrado (versão, data, logs, evidência, aprovação/reprovação).

## Estado na criação deste documento
- Em 29/11 o repositório possui `updates/test.json` com `state: paused` apontando HF12-RC1-PLAY-PWA-ACTIONS-HF2 e erro 502, e `updates/candidates/hf12-hf7-chat-play.json` marcado `draft_not_installed`.
- A instalação de HF8 Playback no Samsung foi relatada em conversa anterior; **verificar no dispositivo** antes de assumir que os bytes dessa base já foram publicados.
- O manifesto `updates/plugin-test.json` indica plugin 0.4.50 HF8 Compacto como candidato disponível, **não homologado**.
- GitHub `main` contém código histórico 08G-C3 segundo README; não confundir com instalação recente.
- Referências: `docs/REQUISITOS-CONSOLIDADOS-2026-11-27.md`, `docs/PLANO-UI-PENDENCIAS-2026-11-24.md`, `updates/candidates/hf12-hf7-chat-play.json`, issue #8.
