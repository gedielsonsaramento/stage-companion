# HF14 PWA — refinamento isolado dos cards de mídia

Status: **candidata preparada localmente, sem publicação de release OTA nem instalação confirmada no Samsung**.

Base HF13 SHA256: `aca8b6ca508ca9dc2f55ad8fdfda2f2d76188cd3f8df22d2d8e6ca483e86de40`.
Candidata HF14 SHA256: `aee8c81b1ea270769ae812cc4d7aeacbff0ebd24d24d8f635650e2363420f193`.
Build `mobile-r8-r18-6-rp1-hf14-media-cards-candidate`.

## Mudanças isoladas do Chat/Links
- Cards de imagem com miniaturas menores e proporção preservada, sem preencher horizontalmente o histórico.
- JPG, PNG, WebP, GIF, AVIF e BMP classificados por MIME/extensão. Visualização depende de suporte real do browser.
- Prévia lazy de imagens de até 4 MiB, sob demanda nas demais; foto ampliada em modal com botão fechar.
- Anexos de vídeo abrem em modal ao tocar, sem carregamento automático de conteúdo de vídeo, com erro amigável de codec.
- Arquivos HEIC/HEIF não têm conversão embutida: tenta o decoder nativo, mostra fallback se não houver e mantém download do original.
- Nenhum arquivo original é substituído.

## Segurança e escopo
O browser não executa SVG/HTML como prévia. A PWA usa endpoints autenticados já existentes. **Não corrige** o download de fotos no plugin Spresenter nem o pipeline de conversão HEIC no PC; esses bugs seguem pendentes. Não altera o núcleo de visitantes, Harpa, Oportunidade e Playback.

## Testes
AST/compilação Python, 2 scripts JS embutidos com `node --check` e ZIP CRC verificados. Testes reais no Samsung e com arquivos HEIC/MP4 ainda pendentes.

Para publicar: pacote de publicação via PowerShell `PUBLICAR-HF14-MIDIA-GITHUB.ps1` entregue na conversa; tem confirmação explícita, evita substituir release existente. Ao publicar a release com tag `pwa-hf14-samsung-test`, o workflow poderá promover o canal automático e a instalação poderá ocorrer 03:00–04:59 BRT. **Não anunciar instalação antes de `/health`.**
