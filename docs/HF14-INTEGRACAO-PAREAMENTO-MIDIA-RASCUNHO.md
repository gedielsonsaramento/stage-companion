# HF14 — revisão integrada de pareamento e mídia (rascunho técnico, 02/12/2026)

**Status:** duas candidatas geradas localmente e disponibilizadas na conversa, sem publicação de release OTA ou instalação. HF13 permanece em execução no Samsung.

## Defeito reproduzido por inspeção do plugin 0.4.50

Código fornecido pelo usuário em `StageCompanion-CODIGO-PC-20261201-224651.zip`, arquivo `plugin/dist/ui/team-chat.js`:

```js
var st=String(j.status||'');if(j.online)hidePairCode();else if(playbackPairUntil&&Date.now()>playbackPairUntil)hidePairCode();
```

O polling de `/api/playback/status` oculta **qualquer** código se o receptor anterior já estiver online. O servidor HF13 permite códigos com validade de 600 segundos, mas o plugin mostrava texto de 3 minutos e contava 180 segundos.

## Patch isolado de plugin 0.4.51 (candidato)

- Código só desaparece ao expirar ou por comando do operador, **não** porque outro receptor esteja online.
- Expiração da tela usa `j.expires_seconds` (fallback 600 segundos); texto é derivado da resposta.
- Tooltip avisa que vincular **outro receptor** pode substituir o receptor anterior; isso continua distinto de adicionar controle remoto.
- Núcleo `dist/code.js` não modificado. Sintaxe JS validada com `node --check`. Ainda falta homologar com o plugin atualmente instalado.

Pacote entregue na conversa: `StageCompanion-Plugin-0.4.51-HF14-PAREAMENTO-TESTE.zip`.

## Patch da PWA HF14 (candidato parcial)

- Base HF13 SHA `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40`.
- Miniaturas de imagem mais compactas; toque abre modal com imagem ampliada; Escape/Fechar e saída do Chat fecham o modal.
- Vídeos anexados: cartão compacto `▶ Reproduzir vídeo`; o player abre em modal sob demanda, sem autoplay, e é pausado/limpo ao fechar.
- Áudio mantém controles próprios. Arquivos originais permanecem disponíveis para download.
- HEIC/HEIF: texto claro de que prévia **ainda requer conversão no PC**; não anunciar suporte nativo que o Chrome Android/Edge não oferecem. Preservar arquivo original.
- Python e scripts JS extraídos passaram verificação de sintaxe; integridade do ZIP validada. Ainda sem testes reais de reprodução e envio.

Pacote entregue na conversa: `StageCompanion-HF14-PWA-MIDIA-CANDIDATA-NAO-PUBLICAR.zip`.

## Pendente da próxima rodada (não afirmar concluído)

1. **Tirar inteiramente o receptor Playback e formulário de pareamento do topo do Chat/Links** mantendo exibição legítima do iframe YouTube. Arquitetura proposta: tela `/playback` dedicada e ativa em aba/janela própria; evitar esconder o iframe durante reprodução ou iniciar receptor duplicado. Testar navegação, unlock, gerenciamento de sessão e autorização.
2. Converter HEIC/HEIF para miniaturas JPEG/WebP e MOV para MP4/WebM **somente onde houver codecs e recursos**, preferindo PC plugin/EXE ao Samsung Android 5.1.1. Validar MIME real, limites, arquivos maliciosos, expiração e cache.
3. Corrigir painel de configurações e atualização no mobile, com autenticação administrativa e autorização separada.
4. Integração estável com o plugin para gerar códigos de **controle remoto** distintos de **receptor**; plugin 0.4.51 é só o hotfix para o código do receptor.
5. Testes em PC1, PC2, dois celulares, arquivos HEIC/MP4 e YouTube; sem tocar na Harpa, Oportunidade, Setlist ou visitantes.

**Segurança:** não publicar nova release no canal OTA antes de validar contrato, autenticação e compatibilidade. A existência de chave Spresenter `sp_live_` não substitui credenciais Playback/Samsung e nunca deve aparecer em PWA pública.
