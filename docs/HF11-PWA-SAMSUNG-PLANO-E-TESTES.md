# Stage Companion HF11 — candidata PWA Samsung (02/12/2026)

**Candidata preparada, release ainda não publicada.** HF10 continua homologada e ativa até o monitor OTA receber manifesto de nova release.

Base HF10 SHA-256: `315e562a3452ca9c0be6c03464ba5516b9d304ce8892b76ce79d7557d4b381b5`.
HF11 candidata SHA-256: `686d5079bf3267f662c0c80f889a0dd9dceb6b9e8c822ec2c174ffa31c657243`.

## Alterações no Samsung/PWA
- Botões inspirados no iOS, Play/Pausar/Parar/Início, restritos ao receptor autorizado;
- Comando `restart` aceito em `/api/playback/local-control` (token do receptor obrigatório); receptor já implementava `restart` para YouTube e HTML5;
- Botão Copiar link eliminado; Compartilhar mantém opção de cópia no fallback;
- Sem controles +10/-10 no card PWA;
- Receptor compacto por status, ação Desativar movida para Nome e vínculo;
- YouTube iframe preservado visível no modo vídeo; sem ocultação com risco de quebrar reprodução.

## Verificações
Sintaxe Python e três scripts JS passaram; contrato de transporte e testes de autoria HF10 passaram. **Não testado em navegador/produção.**

## Distribuição
A publicação dos binários requer uma execução autenticada do publicador PowerShell contido em `StageCompanion-HF11-PUBLICACAO-GITHUB.zip` (fornecido na conversa). Ao publicar a release `pwa-hf11-samsung-test`, o GitHub Actions `.github/workflows/promote-samsung-release.yml` tentará promover o SHA da nova release a `updates/auto/channel.json`.

Se o GitHub Actions estiver autorizado, o monitor OTA do Samsung poderá instalar HF11 automaticamente na janela 03h–05h Brasil. **Não atualizar manualmente `updates/auto/channel.json` antes de conferir release/assets.**

### Escopo
Apenas PWA pública Samsung/servidor; sem mudanças no plugin ou EXE. Próximo passo: publicar binários, verificar workflow e acompanhar `--status` no Samsung e testes de campo.
