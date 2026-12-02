# HF13 Samsung/PWA — candidata pronta para testes (02/12/2026)

**HF13 ainda não foi publicada como release nem instalada no Samsung.** HF12 é a base funcional atual.

- SHA256 HF13: `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40`
- SHA256 HF12 anterior: `6b91034916dd7e62f3372ee077f14183b35108968030c3061118bb15b5a477ab`
- Build previsto: `mobile-r8-r18-6-rp1-hf13-remotes-ui-candidate`
- Tag prevista: `pwa-hf13-samsung-test`

## Correções de código

1. **Controle remoto múltiplo:** novos dispositivos podem ser pareados como controladores distintos. Cada um usa token de controle remoto autenticado; testados dois controladores simultâneos sem substituir o receptor. Botões Play/Pausar, Parar e Início comandam o mesmo receptor existente.
2. **Pareamento:** códigos do receptor e do controlador válidos por 600 segundos no servidor. Novo código de controle remoto só é entregue após autenticação administrativa. Temporizador e desvinculação individual.
3. **Layout:** painel de opções recolhível/sobreposto ao histórico; telas mobile/desktop inspecionadas em Chromium, player YouTube permanece visível com 200px mínimos.
4. **Atualizações Samsung:** leitura de versão disponível sem credencial via endpoint público somente de status; instalação permanece protegida por token PC e confirmação, com OTA existente.

## Limite importante

**Ainda existe somente um receptor Playback ativo** de áudio/vídeo. Nova vinculação de receptor substitui o anterior após completar o pareamento. Múltiplos controladores remotos são suportados, não múltiplas reproduções simultâneas. O plugin pode esconder o código antes dos 10 minutos; sua interface só será corrigida na fase posterior.

## Testes

Python e três scripts JS validados; testes HTTP locais confirmaram autenticação, permissões, dois controladores, código 10min, persistência após reinicialização, envio de comando ao receptor, desvinculação e negação de instalação administrativa a controle remoto. Layout estático inspecionado em Chromium (390px e 1280px). Testes de campo Android/YouTube pendentes.

## Publicação e rollback

Usar pacote `StageCompanion-HF13-PUBLICACAO-GITHUB.zip` fornecido na conversa e executar `PUBLICAR-HF13-GITHUB.ps1` com GitHub CLI autenticado. Só publicar quando aceitar a atualização automática na janela 03:00–04:59 BRT. O script de OTA fará backup HF12 antes da instalação; confirmar `/health` antes da homologação.

Plugin e EXE mantidos inalterados.
