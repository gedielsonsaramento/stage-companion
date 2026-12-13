# Stage Companion — Estado mestre, produção, testes e pendências

**Revisão:** 13/12/2026 • **Referência:** HF18 • **Escopo:** Samsung/Termux, ponte EXE Windows, PWA local/online, plugin Spresenter, Playback e multi-PC.

> **Fonte da verdade operacional:** separar **observado em execução**, **homologado funcionalmente**, **publicado no GitHub** e **planejado**. Um build publicado não significa instalado; o texto "SINCRONIZADO" não significa que Playback e comandos remotos estejam homologados. Este documento prevalece sobre status históricos desatualizados da checklist de 29/11; os registros antigos permanecem para rastreabilidade.

## Atualização de 13/12/2026 — HF18-RC7-HF1 (candidata de estabilidade do plugin)

**[CANDIDATA / NÃO INSTALADA]** Após o operador fornecer `StageCompanion-HF18-RC7-Instalador-e-Plugin.zip` e a RC4 anterior, foi extraído o plugin real **0.4.72** e gerada a candidata **0.4.73 HF18-RC7-HF1** sobre esses arquivos. **Não houve alteração do EXE, Samsung, PWA ou PCs em produção.**

- **Falhas demonstradas no código 0.4.72:** um erro de GET de status mudava o receptor para `offline` imediatamente; a rotina de polling não bloqueava consultas de status sobrepostas; falha de `pc2_roles_list` apagava cartões e removia o modo de vínculo por papéis, mesmo quando já existia uma leitura válida.
- **Correção candidata:** estado anterior preservado como **não confirmado**, bloqueio de consultas de status sobrepostas, cartões preservados em falhas transitórias com ações desabilitadas, atualização manual sempre disponível, retry progressivo até 20 s, nova renderização ao recuperar, confirmação de Início quando retorno é `pausado` e diagnóstico somente com evento/HTTP/latência sem credenciais.
- **Diagnósticos adicionados à exportação:** `PLAYBACK_COMMAND_TX`, `PLAYBACK_COMMAND_ACCEPTED`, `PLAYBACK_COMMAND_ACK`, `PLAYBACK_COMMAND_FAIL`, `PLAYBACK_STATUS_FAIL`, `PLAYBACK_STATUS_RECOVERED`, `ROLE_SYNC_FAIL`, `ROLE_SYNC_RECOVERED`.
- **Verificações locais:** `node --check` no JS principal e no Chat/Links, ZIP CRC, manifesto e **6 cenários simulados Node OK**. **Não equivale a homologação no Spresenter real.**
- **Artefato de teste:** `StageCompanion-HF18-RC7-HF1-ESTABILIDADE-PLUGIN-DIAGNOSTICO.zip` com plugin importável, backup 0.4.72, alterações e monitor somente leitura. SHA256 do plugin: `1e6f0e42bf249d05958bdf8cfe5732ea2906b47f05d95b3294127e17da841dd6`.
- **Limite explícito:** o pacote RC7 traz o **instalador Windows compilado** e `Fonte-online/somente-revisao-HF18-RC7.py`, que é fonte do servidor Samsung, **não fonte da ponte Windows**. Sem Go/Windows HF18-RC7 não há correção interna de timeout/reconexão do EXE. Não renomear este trabalho como “EXE estável”.
- **Próximo gate:** instalar apenas no PC de teste, reproduzir intermitência com o monitor, exportar novo diagnóstico e validar os eventos de falha/recuperação e os ACKs. Preservar canal GitHub plugin 0.4.53 até release e autorização.

## Novo teste 13/12/2026 15:26–15:28 BRT — monitor EXE HF18-RC7

**[EVIDÊNCIA / SEM ALTERAÇÃO]** Foram recebidos `amostras.csv` e `resumo.txt` do monitor de 90 s no PC de ensaio (11 amostras, 15:26:44–15:28:09).

- Em **11/11 amostras**, `/api/meta` respondeu com sucesso, `RemoteConnected=True`, `ReplicaStatus=SINCRONIZADO`, `SpresenterConnected=True` e `PublicConnected=True`.
- A porta local **8090 manteve o mesmo PID 8832**; a auxiliar **18092 estava ouvindo** em 11/11.
- O monitor indicou **11 falhas de 11** exclusivamente porque `SamsungTCP=False` no teste direto `192.168.2.5:8080`. Não ocorreram falhas de `MetaOK` nem sinal de reinício.
- **Interpretação correta:** comunicação local/ponte estável na janela observada; **caminho TCP direto ao Samsung falhou ou o monitor expirou após 1.100 ms**, apesar de a ponte informar remoto conectado. O monitor antigo conta qualquer teste TCP negativo como “falha”, sem diferenciar falha do EXE de inacessibilidade do destino. Não concluir que o EXE caiu 11 vezes.
- **Próximo passo:** `Test-NetConnection 192.168.2.5 -Port 8080 -InformationLevel Detailed` e GET `/health` com timeout maior, sem expor tokens. Checar se o IP Samsung ainda é esse e se o PC está na mesma LAN. Se LAN passar, correlacionar logs do plugin **0.4.73** para isolar erros de Playback/ACK. Não abrir portas nem alterar o Samsung apenas com este CSV.

### Correção de contexto — localização remota do PC de teste (13/12/2026)

**[CONFIRMADO PELO OPERADOR]** Na sessão do monitor de 15:26–15:28, o PC de ensaio estava **fora da rede LAN da igreja**. O IP privado Samsung `192.168.2.5:8080` não era alcançável a partir dessa localização; o acesso remoto deve utilizar `https://adm.polegarmidiaserver.com.br/`.

**Retificação:** as 11 ocorrências de `SamsungTCP=False` são **falsos positivos de diagnóstico de conectividade LAN fora da LAN**; **não são evidência de queda ou instabilidade do EXE**. Em 11/11 amostras o EXE `/api/meta` respondeu e informou `RemoteConnected=True`, `ReplicaStatus=SINCRONIZADO`, `SpresenterConnected=True`; processo local 8090 com PID estável. A conexão WAN informada pela ponte ainda deve ser comprovada por comandos autenticados e ACK do receptor, não apenas pelo status agregado.

**Revisão obrigatória do monitor:** identificar o cenário LAN/WAN. Quando LAN não disponível, classificar o teste ao IP privado como `NÃO APLICÁVEL`, não `FALHA`. Monitorar acesso público por HTTPS/443 e HTTP GET básico à origem, sem assumir que `/health` ou `/api/playback/status` públicos estejam expostos; distinguir erros 401/403 de conexão e de rota; não enviar token ou URL com parâmetros sensíveis nos relatórios. Não abrir portas por causa do falso positivo.

**Próxima validação HF18:** correlacionar falhas reais entre plugin 0.4.73, ponte local HF18-RC7, domínio público e ACK de Playback durante uma execução no PC de ensaio remoto. Documentar estado do receptor, resposta e tempos; não declarar estabilidade total apenas pelo HTTP 200 da ponte.

### Validação de domínio público — 13/12/2026

**[CONFIRMADO PELO OPERADOR]** No PowerShell Windows 5.1, `Test-NetConnection adm.polegarmidiaserver.com.br -Port 443` retornou `TcpTestSucceeded: True`, DNS `186.225.250.5`, interface `Wi-Fi` e origem `192.168.2.52`. `Invoke-WebRequest https://adm.polegarmidiaserver.com.br/` retornou **HTTP 200**, com timeout de 15 s.

**Interpretação:** DNS, TCP 443, TLS e resposta básica da página pública estão operacionais a partir desta rede. O IP de origem privado `192.168.2.52` não comprova estar na LAN do Samsung: podem existir duas redes distintas usando a mesma faixa `192.168.2.0/24`. **Não comprova** rotas autenticadas de Playback, ACK, sessão, receptor conectado ou estabilidade de comandos. Persistem como pendências as falhas intermitentes observadas no plugin e no Playback.

**Próximo diagnóstico:** com plugin **0.4.73 HF18-RC7-HF1** somente no PC de teste, observar `Atualizar cartões`, executar Play/Pausar/Parar/Início apenas com receptor autorizado online e exportar logs novos `PLAYBACK_COMMAND_*`, `PLAYBACK_STATUS_*`, `ROLE_SYNC_*`; correlacionar com estado/latência da ponte. Evitar imprimir dados sensíveis de `/api/meta` e links com tokens.

## 13/12/2026 — HF18-RC7-HF2 — correções em código, ainda não instaladas

**[CANDIDATA, NÃO EM PRODUÇÃO]** A partir dos fontes exatos de `StageCompanion-HF18-RC7-Instalador-e-Plugin.zip`, com base no plugin 0.4.73 HF1, foi preparado:
- `StageCompanion-Plugin-0.4.74-HF18-RC7-HF2-TESTE.zip`, SHA256 `e278aab88e9b5d42052fd6f7b60d5d7ec94d31e7f27324ce9437ecaccdf8d50b`.
- `StageCompanion-Samsung-HF18-RC7-HF2-CANDIDATA.py`, SHA256 `0b60073e5560a06b199e5cbdd402a791d1e4ae8fc327ab79887de94220c81274`; fonte base RC7 SHA256 `45e665f967e041a60b210d4ed3b2ca91cbab25c5dda55320433556f71fa53449`.
- Pacote conjunto `StageCompanion-HF18-HF2-TESTE.zip`, SHA256 `705d87b75fa579e7f04d0466e26a2f02aa6da02a2b5e2d87b8c5322b59700572`.

**Bugs trabalhados no código:**
1. Vínculo da PWA gerenciada pelo plugin (principal/auxiliar/controle) persistente na reabertura; token revogado não deve ser usado, nova credencial aprovada recuperada após perda.
2. O receptor gerenciado não deve voltar a pedir código de seis dígitos; modo legado de código continua como fallback quando a gestão por papel não estiver ativa.
3. Áudio/inatividade sem caixa flutuante no Chat; iframe permanece ativo fora da tela para MP3/M4A; YouTube e autorização exigida pelo navegador continuam visíveis conforme regras e restrições do browser.
4. Consultas de status com falha não apagam o último estado; comandos Play/Pause ficam bloqueados até nova confirmação.
5. Plugin 0.4.74: **um botão Play/Pause global**, verificando estado autenticado em cada clique; sem envio se receptor offline, mídia ausente, comando pendente ou status não confirmado. Neon verde/âmbar/vermelho depende do estado/ACK. Geradores de código antigos ficam ocultos quando o painel de vínculos gerenciados estiver funcionando.

**Qualidade:** Python `py_compile` OK; 3 scripts JavaScript extraídos do HTML Samsung passaram `node --check`; JS de plugin passou `node --check`; ZIP CRC OK; 5 cenários de permissões/revogação/reinicialização/ACK com estado simulado e 7 cenários do botão Play/Pause OK. **Não são testes no Spresenter ou no Samsung real.**

**Pendências críticas NÃO RESOLVIDAS pela candidata:** fonte da ponte Windows **HF18-RC7** não foi fornecida no instalador (apenas o EXE binário); não foi possível recompilar EXE nem sua PWA local. O servidor Samsung não foi atualizado. Estado da rede/ACK real do Playback ainda precisa de homologação e telemetria. **Não publicar OTA nem substituir fonte em produção sem backup e checagem de hash/compatibilidade.**

**Próximo gate:** importar plugin 0.4.74 apenas no PC de ensaio; comparar o controle Play/Pause, erros HTTP e cartões; validar a candidata Samsung em ambiente isolado antes da instalação remota. Priorizar recuperação/compilação dos fontes Windows RC7 para corrigir a PWA local e áudio nativo em segundo plano.

## 1. Legenda e critérios

- **[OBSERVADO]** versão ou componente visto em captura, log ou consulta do usuário; não significa teste completo.
- **[VALIDADO PARCIAL]** caso de uso demonstrado com limitações registradas.
- **[CONFIGURADO]** mudança persistida, mas sem teste final após reinício.
- **[PUBLICADO]** manifesto/release no GitHub; não é prova de instalação.
- **[CANDIDATA]** artefato/ideia experimental, não autorizado para produção.
- **[PENDENTE]** ainda não implementado ou não validado em campo.
- **[BLOQUEADO]** depende dos fontes exatos e da confirmação do protocolo.
- **[HISTÓRICO]** estado de outra data, não deve ser confundido com o atual.

## 2. Matriz operacional — 13/12/2026

| Componente / ambiente | Versão / evidência mais recente | Status seguro | Observação |
|---|---|---|---|
| **Samsung/Termux ativo** | Ponte HF18-RC7 reportou `replicaBuild=mobile-r8-r18-6-rp1-hf18-playback-foreground-clipe`, `remoteConnected=true`, `replicaStatus=SINCRONIZADO` | **[OBSERVADO] HF18 em operação; não homologado integralmente** | A confirmação é indireta pela ponte; obter `/health` local para validação direta. |
| **Canal OTA Samsung GitHub** | `updates/auto/channel.json` publica **HF17**, SHA `e38c5a75…` | **[PUBLICADO] HF17** | **Divergência de versão:** HF18 observado na ponte ≠ manifesto HF17; não promover OTA sem reconciliar. |
| **OTA do Samsung** | Monitor horário com instalação automática reportado/configurado em 06/12 | **[OBSERVADO HISTÓRICO]** | A documentação no GitHub ainda descreve procedimento proposto; rever configuração e logs reais antes de publicar release. |
| **PC DE TESTE — EXE/ponte local** | `0.8G-R18.6-RP1-HF18-RC7-NOME-E-VINCULO` na porta local 8090 | **[OBSERVADO] conectado; instabilidade Playback** | `/api/meta` HTTP 200; rota `/api/playback/status` existe e retorna HTTP 403 sem sessão; não é sucesso de comando. |
| **PC DE TESTE — aplicação Ensaio** | `StageCompanion-HF18-RC7-Ensaio.exe` → `abrir_ensaio_hf18.py` (Python 3.13) → servidor portátil | **[OBSERVADO] cadeia de processos** | Auxiliar local na porta 18092. Não existem indícios de duas pontes ocupando a mesma porta. |
| **PC DE TESTE — inicialização Windows** | HKCU Run passou a apontar para `Ensaio.exe`; backup `startup-backup.txt` criado | **[CONFIGURADO]**, **não homologado após reinício** | Último boot informado: 12/12 16:07, antes da alteração; PIDs permaneceram iguais. |
| **PC DE TESTE — plugin Spresenter** | `0.4.72 / HF18-RC7` em capturas e log `PLUGIN_INIT` | **[OBSERVADO] parcialmente funcional** | Log exportado com apenas 3 eventos de inicialização; não registra Play, pareamento e falha de conexão. |
| **PC DE TESTE — PWA local** | HTTP 200 na porta 8090; Chat/Links com 2 mensagens sincronizadas | **[OBSERVADO] visual e controles parciais** | Marcadores `backdrop-filter`, `teamComposeToggle`, `stage-clip` existem; efeito de vidro e clipe **não equiparados** ao Samsung; marcador `neon` ausente. |
| **PC DE TESTE — Playback** | Ao abrir a janela “PC Playback”, PWA mostrou **1 de 1 receptores online** e comando Play funcionou; cartão plugin já exibiu “Parar · executado” | **[VALIDADO PARCIAL]** | Em outros momentos cartão offline / “O EXE não obteve resposta do Samsung”; player depende da janela aberta; não homologado. |
| **PC DE TESTE — rede** | Samsung acessível por TCP/8080, via Wi-Fi; `remoteConnected=true`; 8090 e 18092 apenas loopback | **[OBSERVADO] conectividade básica OK** | Não alterar firewall ou abrir portas sem necessidade; replicação geral não garante comandos de mídia. |
| **PC DA IGREJA** | Histórico de plugin 0.4.56 e atualização da ponte Playback Bridge RC1 com rota 403 protegida | **[HISTÓRICO, versão atual não reconfirmada]** | Não afirmar que HF18-RC7 ou plugin 0.4.72 foram instalados na igreja. Backup do EXE antigo foi realizado. |
| **Canal plugin GitHub** | `updates/plugin-test.json` publica **0.4.53** | **[PUBLICADO] 0.4.53, instalação manual** | Diverge da 0.4.72 vista no PC de teste. Não atualizar manifesto sem ZIP válido, SHA e release. |
| **Fontes HF18-RC7 EXE e plugin 0.4.72** | Não localizados integralmente nos arquivos acessíveis da revisão | **[BLOQUEADO]** para novo EXE validado | Não substituir a HF18 por base antiga HF5/RC1. |

## 3. O que está funcional ou aprovado parcialmente

1. **Comunicação básica e replicação:** EXE responde via `/api/meta`; Spresenter conectado; ponte indica Samsung online e estado geral sincronizado; um PC conectado. Isso **não** homologa Playback.
2. **Rede:** a conexão TCP até o Samsung funcionou a partir do PC de teste; serviços 8090/18092 ligados apenas ao localhost são comportamento local possível, não prova de defeito.
3. **Playback:** com janela “PC Playback” aberta, a PWA reconheceu um receptor e o Play executou; há pelo menos um ACK visível de Parar. **Instável/intermitente**.
4. **Interface online Samsung:** HF17 trouxe efeito de vidro aprovado (base ASUS); captura posterior mostrou versão HF17 instalada e GitHub HF17. Um build HF18 apareceu depois na ponte; reconfirmar a versão diretamente no Samsung.
5. **Início automático:** chave HKCU Run aponta para o **Ensaio.exe** correto e foi registrada com sucesso; falta reiniciar e comprovar comportamento.
6. **Histórico funcional a preservar:** visitantes; Harpa e Oportunidade separados; Setlist com agrupamento/reordenação por pessoa; Retorno do Pastor e RT Músicos; Chat/Links; banner “Seja Bem-Vindo”; sincronização multi-PC. Estas são **referências de regressão**, não certificação automática da HF18.

## 4. Backlog priorizado — EXE + PWA local primeiro

| ID | P | Estado | Correção e critério objetivo de aceite |
|---|---|---|---|
| **E01** | P0 | [PENDENTE] | **Estabilidade do EXE**: sem timeouts intermitentes falsamente marcados como desconexão; retries com backoff, sem consultas sobrepostas, heartbeat, reconexão e telemetria. Testar Wi-Fi oscilando, recuperação e 30 min de operação. |
| **E02** | P0 | [PENDENTE] | **Pipeline Playback**: separar requisição, aceite do Samsung, entrega, execução e ACK; cada comando tem `command_id` e receptor; UI não exibe sucesso antes de ACK. Validar Play/Pausar/Parar/Início por destino. |
| **E03** | P0 | [PENDENTE] | **Receptor sem janela flutuante**: para MP3/M4A/WAV, reprodução persistente em segundo plano no EXE; não depender do painel “PC Playback” do Chat. YouTube mantém player visível conforme regras da plataforma. |
| **E04** | P0 | [PENDENTE] | **Vinculação sem código, por aprovação no plugin**: a PWA solicita; operador escolhe função principal/auxiliar/controle e aprova/revoga; identidade do dispositivo e credencial próprias; nome por si só nunca concede privilégio. |
| **E05** | P0 | [PENDENTE] | **Vários PCs Playback**: IDs/credenciais separadas, principal/reserva/espelho, destino por comando, ACK por receptor e sem áudio duplicado não solicitado. Depende de alteração do Samsung em teste isolado. |
| **E06** | P1 | [CONFIGURADO] | **Início com Windows**: configuração HKCU Run pronta; confirmar após boot real, uma ponte por porta, Ensaio aberto e reconexão automática sem PowerShell manual. |
| **E07** | P1 | [PENDENTE] | **PWA local igual à online**: vidro/desfoque real com wallpaper, painel e textos nítidos, clipe com reações animadas, upload/links consistentes. Marcador em HTML não comprova comportamento. |
| **E08** | P1 | [PENDENTE] | **Neon/feedback por comando**: enviando, ACK, falhou, expirou; cores Play/Pausa/Parar/Início refletindo estado do receptor, não clique nem ACK antigo. |
| **E09** | P1 | [PENDENTE] | **Botão único Ativar/Desativar**: remover botão vermelho redundante, fluxo claro de vínculo/estado, confirmação ao interromper; preservar retomada. |
| **E10** | P1 | [PENDENTE] | **X por mídia/link/música**: remoção individual autorizada e sincronizada entre PWA, plugin e controle; exclusão não deve ressurgir no resync nem apagar Setlist/arquivos indevidamente. |
| **E11** | P2 | [PENDENTE] | **Atualizador/diagnóstico EXE**: status separado para Samsung/replicação/receptor, versão/rollback, relatórios sem tokens, erros HTTP e tempos. |
| **E12** | P1 | [PENDENTE] | **Verificação de firmware/fonte em uso**: reconciliar HF18 runtime Samsung x HF17 manifesto e obter fontes exatos da ponte HF18-RC7 antes de compilar. |

## 5. Backlog — plugin Spresenter depois de estabilizar EXE

| ID | P | Estado | Correção e critério de aceite |
|---|---|---|---|
| **P01** | P0 | [PENDENTE] | Gestão central de PWAs/dispositivos: pedidos pendentes, autorizar/revogar, renomear, papel principal/auxiliar/controle, online/offline e última confirmação por dispositivo. |
| **P02** | P0 | [PENDENTE] | Comandos Play/Pausar/Parar/Início com neon e ACK real; destinar a um receptor ou grupo selecionado; impedir reenvio duplicado. |
| **P03** | P0 | [PENDENTE] | Diagnósticos atuais do plugin: `PLAYBACK_COMMAND_TX`, `ACK`, `FAIL`, `PAIR_REQUEST`, `PAIR_RESULT`, `REMOTE_CONNECTION_CHANGE`, HTTP/latência, sem credenciais. A exportação HF18-RC7 tinha só 3 eventos de inicialização. |
| **P04** | P1 | [PENDENTE] | **VISITANTES piscando** com 2 PCs: evitar reescrita visual idêntica, revisar concorrência/revisão/eco, e testar com 1, 2, 3 PCs. O vídeo corrigiu a hipótese: NÃO era texto da Oportunidade de Louvor. |
| **P05** | P1 | [PENDENTE] | X individual em Chat/Links e lista Playback, permissões, confirmação e sincronização. Diferenciar retirar da fila versus excluir histórico/mídia original. |
| **P06** | P1 | [PENDENTE] | Visual plugin coerente com PWA (vidro, clipe animado, botões neon, responsividade e clareza de estado). |
| **P07** | P1 | [PENDENTE] | Atualizador GitHub: canal teste 0.4.53 apesar da 0.4.72 de ensaio; ZIP correto, SHA, backup, sem anúncio enganoso nem instalação sem consentimento. |
| **P08** | P2 | [PENDENTE] | Testar regressão de Visitantes, Louvor, Harpa, Setlist, avisos, banner, Retorno do Pastor/RT Músicos e múltiplos PCs após cada correção. |

## 6. Dependências servidor Samsung e segurança

| ID | Estado | Dependência |
|---|---|---|
| **S01** | [PENDENTE] | Múltiplos receptores com identidade/token independentes. Na lógica antiga há um único `receiver_token`; cadastrar outro substitui o anterior. |
| **S02** | [PENDENTE] | Autorização sem código por pedido pendente, aprovação de operador, privilégios por função, revogação imediata e proteção contra solicitação falsa/duplicada. |
| **S03** | [PENDENTE] | Comandos endereçados por `receiver_id`, ACK verdadeiro por receptor, estado + heartbeat e failover explícito. |
| **S04** | [PENDENTE] | Exclusão sincronizada idempotente com ID estável, revisão e tombstone; impedir retorno de item deletado. |
| **S05** | [PENDENTE] | Revisar atualização pela PWA: verificação pública, instalação restrita a operador com autorização curta; evitar token administrativo permanente na PWA pública. |
| **S06** | [PENDENTE] | Reconciliar runtime HF18, manifesto HF17 e monitor OTA. Publicação OTA pode reiniciar o Samsung; não atualizar automaticamente durante testes sem plano de rollback. |

## 7. Bugs catalogados e decisões que não devem se perder

- **Texto piscando:** a evidência correta do vídeo é **VISITANTES** nos dois PCs. A candidata plugin 0.4.57 HF18-RC1 foi escrita para Oportunidade de Louvor e **não homologa** Visitantes.
- **Sincronização não é Playback:** `remoteConnected=true` e `replicaStatus=SINCRONIZADO` coexistiram com cartões de receptor offline e “O EXE não obteve resposta do Samsung”.
- **Janela Playback:** Play só foi demonstrado após abrir “PC Playback”. Pedido atual é áudio de arquivos locais em segundo plano **sem caixa flutuante**; YouTube precisa manter apresentação visível.
- **Vínculo sem código:** apenas autorização explícita no plugin, com identificação independente do nome; permitir revogação isolada sem perder os demais dispositivos.
- **Feedback neon:** estados **comando enviado / aceito / executado / falhou** distintos de **reproduzindo / pausado / parado / offline**.
- **Remoção com X:** restrita ao operador autorizado; confirmar e propagar, nunca remover Setlist sem comando específico.
- **Visual:** o código da PWA local contém termos de blur/clipe, mas os efeitos atuais **não equivalem** aos da PWA Samsung. Equalizar tela e comportamento.
- **Logs:** `server.log` observado terminou em 10/12 com `plugin_disabled`; não usar para diagnosticar instabilidade de 13/12. Exportações do plugin 0.4.72 têm somente 3 eventos.
- **Privacidade e segurança:** não publicar `publicUrl` com `?v=`, tokens, API keys, nomes sensíveis de arquivos e credenciais; não abrir portas locais na LAN sem autenticação. Renovar credencial exposta se conceder acesso.
- **Fontes:** a base Go HF5-RC2 e a Bridge RC1 são históricos; compilar HF18 exige fontes de EXE/launcher/PWA/Plugin **da RC7**.
- **Inicialização:** alterar HKCU Run para o Ensaio foi concluído em 13/12; **nenhum reboot posterior comprovado**.

## 8. Plano de execução e homologação (somente PC de teste)

1. **Linha de base e fonte exata:** coletar código HF18-RC7 do EXE/launcher/PWA/plugin 0.4.72; registrar SHA, build e backup; nunca reaproveitar HF5 como se fosse HF18.
2. **Estabilidade:** rodar monitor da HF18 (coleta sem POST) durante falha real; correlacionar tempos e erros de plugin → EXE → Samsung. Corrigir timeouts/retry/ACK na fonte e recompilar em ensaio.
3. **Receptor e pareamento:** testar sem/ com janela, áudio local, YouTube visível, autorização por plugin, revogação, dois receptores, um auxiliar e um controle.
4. **Interface:** fazer equivalência visual da PWA local com o vidro/clipe HF17+, neon com ACK e X individual, sem regressão de anexos/links.
5. **Plugin:** integrar autorização, estado, neon, X e telemetria; corrigir VISITANTES com isolamento de alteração visual e checagem de revisão.
6. **Simulação e campo:** 1/2/3 PCs com perda de rede, reconexão, dupla execução, reboot; comparar com vídeo de VISITANTES e validar que não há piscar nem escrita duplicada.
7. **Publicação:** registrar release, hash e changelog. Atualizar GitHub manifest **somente depois** do artefato publicável e testes; promover para igreja após aprovação explícita.

### Gate de aprovação

- 30 minutos de operação, 0 comando perdido sem erro registrado e recuperação demonstrada após desconexão.
- Receptor principal/auxiliar/controlador com papéis e credenciais isoladas, vínculo e revogação funcionando.
- PWA local comparável visualmente à online e comandos neon dependentes de ACK verdadeiro.
- Exclusão X não ressuscita após sincronizar e não toca na Setlist.
- VISITANTES sem piscar em 2 PCs e sem regressão em Harpa/Louvor/Setlist/RT.
- Início automático após reboot validado e ponte única.
- SHA do artefato, pacote de rollback, logs e checklist assinados pelo teste antes de instalar na igreja.

## 9. Arquivos e referências

- Histórico longo: `docs/CHECKLIST-MESTRA-CORRECOES-MELHORIAS-2026-11-29.md`.
- Referência visual aprovada: `docs/PWA-CHAT-LINKS-VIDRO-2026-12-04.md`.
- Canal Samsung: `updates/auto/channel.json` (**HF17** no GitHub na data).
- Canal plugin: `updates/plugin-test.json` (**0.4.53** no GitHub na data).
- Plano HF18 de 13/12: `StageCompanion-PLANO-EXE-PWA-PLUGIN-HF18-2026-12-13.zip` (diagnóstico e matriz).
- Monitor HF18: `StageCompanion-HF18-KIT-ESTABILIDADE-EXE-TESTE.zip` (leitura, não corrige o EXE).

**Controle de alterações:** esta é a primeira consolidação do estado HF18. Atualizar esta página sempre que um teste mudar o status de um item; registrar data, PC, versão e evidência. **Não marcar item como concluído apenas por compilar ou publicar.**
