# HF14 — atualização do plugin diretamente pelo GitHub (candidata 0.4.53)

**Situação:** ZIP candidato criado e testado localmente; release **ainda não publicada**. O plugin continua com instalação manual no Spresenter. Samsung/OTA não faz parte deste fluxo.

## O que mudou
- Cabeçalho e painel exibem versão instalada **0.4.53**.
- Consulta de `updates/plugin-test.json` diretamente no GitHub por HTTPS.
- Compara a versão publicada com a instalada; botão **Baixar ZIP pelo GitHub** só fica habilitado para uma versão superior e publicada no canal.
- Abre asset oficial de release no navegador, sem depender da ponte EXE/localhost.
- SHA-256 do manifesto é apresentado ao operador **para conferência manual**; não afirmar que o download direto é validado criptograficamente pelo plugin.
- Mantém a **importação manual do ZIP** no Spresenter; nenhum mecanismo de instalação automática.
- Pacote construído a partir do candidato 0.4.52; **não contém ainda** aba Controles Remotos nem o conserto do download de HEIC no plugin.

## Candidata
- Release prevista: `plugin-0.4.53-hf14-github-test`.
- ZIP: `StageCompanion-Plugin-0.4.53-HF14-GITHUB-DIRETO-TESTE.zip`.
- SHA256: `2d1cefc546757a5e99758483809881deb82f582047ad383b2cdb7325b6d4f402`.
- Testes locais: sintaxe JavaScript, manifest.json, integridade ZIP.
- **Não homologada no Spresenter**.

## Publicação
O pacote de publicação inclui `PUBLICAR-PLUGIN-0.4.53-GITHUB.ps1`, executável no PC com `gh` autenticado; publicação no GitHub deve ser confirmada pela saída do comando. **Só após existir release com ZIP e checksum correspondente**, atualizar `updates/plugin-test.json` (versão, link asset, SHA-256, bytes). Não anunciar versão inexistente.

O canal GitHub vigente ainda aponta para plugin 0.4.50 (HF8). O Samsung permanece HF13, independente da distribuição do plugin.
