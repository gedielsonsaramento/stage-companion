# HF17 — Portar transparência Chat/Links aprovada no ASUS para Samsung

**Revisão preparada sobre a HF16, mas ainda não publicada como release OTA nem instalada no Samsung.**

Fonte da aprovação ASUS: [PWA-CHAT-LINKS-VIDRO-2026-12-04.md](./PWA-CHAT-LINKS-VIDRO-2026-12-04.md), *segunda implementação*. A primeira abordagem com `backdrop-filter` isolado não apresentou o wallpaper corretamente e foi descartada.

## Escopo exato
- Copiar `background-image` da camada `.bg` existente para `--team-glass-wall` no painel `#teamSheet`.
- Adicionar `teamGlassWall` ao abrir Chat/Links e reaplicar após `applyAppearance()` se o Chat estiver aberto.
- Aplicar `blur(11px)` somente em `::before`, com gradiente de contraste em `::after`. Texto, mídias, clipe, composer e botões permanecem sem desfoque.
- Sem imagem de laboratório. No modo compatibilidade, não aplicar filtro; sem imagem, usar fundo padrão.
- Não modificar telas iniciais, plugin, EXE, API de Playback, autenticação, atualizador ou dados da igreja.

## Artefato HF17
- Build: `mobile-r8-r18-6-rp1-hf17-chat-glass-asus-approved-candidate`
- SHA-256: `e38c5a7535af617b8c70fd33d1282c6474d7a940ab2b48b6a179f841dec3eba3`
- SHA base HF16: `a8457bf251b6579c64bda898bbd3b0fff951bbfa2777904ee9f2e7df29f289d3`
- Asset release planejado: `StageCompanion-Samsung-HF17-CANDIDATA.py`
- Tag planejada: `pwa-hf17-samsung-test`
- Pacote local fornecido na conversa: `StageCompanion-HF17-CHAT-VIDRO-PUBLICACAO-GITHUB.zip`

## Testes
Compilação Python/AST, sintaxe JavaScript da PWA por Node e integridade do ZIP aprovadas. **Ainda pendente:** testar no Samsung com o wallpaper real, nas telas celular/tablet; scroll, mídia, link YouTube, upload/download e controles remotos. HF16 permanece no canal OTA até a publicação controlada da HF17.

## Publicação
Extraia o pacote no Windows e execute `PUBLICAR-HF17-CHAT-VIDRO-GITHUB.ps1`, com confirmação `PUBLICAR-HF17`. **Criar a release pode acionar automaticamente a promoção do canal OTA e instalação entre 03:00–04:59 BRT**, por isso não publicá-la quando o servidor estiver em uso. No Termux, verificar `--check`, depois `--apply-now` se seguro, e confirmar `/health`.

A HF17 **não corrige** HEIC e bug de download de fotos pelo plugin; permanecerão registrados separadamente.
