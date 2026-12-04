# Próxima atualização da PWA: efeito de vidro no Chat / Links

**Estado em 04/12/2026:** a segunda implementação foi aprovada visualmente por Gedielson no celular, na PWA isolada do ASUS. É candidata para a próxima atualização de personalização. Ainda não está publicada nem instalada na PWA oficial do Samsung.

## Mudança aprovada

Ao tocar em **AD Madureira**, o painel de **Chat / Links** abre com uma cópia do plano de fundo da própria PWA atrás do conteúdo. Só essa camada recebe desfoque. Texto, botões e mídia ficam na frente, sem desfoque. A primeira tentativa, com apenas transparência e `backdrop-filter`, não mostrou o fundo no aparelho e não deve ser usada como referência.

A implementação adotada lê a imagem aplicada em `.bg` ao abrir o Chat e quando a personalização termina de carregar. O painel recebe a propriedade `--team-glass-wall` e a classe `teamGlassWall`. Sua camada `::before` desenha a imagem com `blur(11px)`; a `::after` adiciona contraste. Ambas ignoram toques. No modo de compatibilidade, o fundo fica discreto e sem filtro. Sem imagem disponível, permanece o fundo normal do painel.

## Escopo e validação

- **Aprovado no ASUS:** formas do papel de parede apareceram desfocadas atrás do Chat. A imagem colorida usada no laboratório é uma amostra e não deve entrar no pacote oficial.
- **Verificado visualmente no ASUS:** o link do YouTube aparece como cartão com miniatura e ações; a foto aparece em uma única bolha com nome, detalhes e ações. A execução do vídeo e o download do original ainda precisam ser testados.
- **Ajuste de rótulo pendente:** no ASUS, a foto mostra “Temporário no Samsung”. Preferir um rótulo neutro, como “Temporário no servidor”, em uma revisão futura.
- **Antes de publicar:** conferir com o papel de parede real, validar celular e tablet, rolagem, foto, vídeo sob toque, download e edição do vínculo de Playback. O comando Parar e suas regras de acesso não fazem parte desta mudança.
- Não alterar a versão oficial, o atualizador do GitHub, o plugin, o EXE, o endereço da PWA nem as configurações dos servidores ao registrar esta nota.

## Código de referência da segunda implementação

Aplicar após as regras anteriores de `#teamSheet`. A imagem de demonstração, o túnel e a configuração de laboratório não fazem parte do código abaixo.

```css
#teamSheet.teamCompactSheet.teamGlassWall{
 isolation:isolate;overflow:hidden;background:#15273b!important;
 -webkit-backdrop-filter:none!important;backdrop-filter:none!important
}
#teamSheet.teamGlassWall::before{
 content:"";position:absolute;inset:-14px;pointer-events:none;z-index:-2;
 background-image:var(--team-glass-wall);background-size:cover;background-position:center;
 -webkit-filter:blur(11px);filter:blur(11px)
}
#teamSheet.teamGlassWall::after{
 content:"";position:absolute;inset:0;pointer-events:none;z-index:-1;
 background:linear-gradient(155deg,rgba(9,20,35,.29),rgba(9,20,35,.53))
}
#teamSheet.teamGlassWall .teamMessages{background:rgba(4,16,31,.24)}
#teamSheet.teamGlassWall .teamDock{background:rgba(10,27,44,.80)}
#teamSheet.teamGlassWall #teamComposer{background:rgba(10,27,44,.80)}
body.compat #teamSheet.teamGlassWall::before{
 -webkit-filter:none;filter:none;opacity:.27
}
```

```js
function syncTeamGlassWall(){
 var sheet=$('teamSheet'),wall=document.querySelector('.bg');
 if(!sheet||!wall)return;
 var img=window.getComputedStyle(wall).backgroundImage;
 if(img&&img!=='none'){
  sheet.style.setProperty('--team-glass-wall',img);
  sheet.classList.add('teamGlassWall');
 }else{
  sheet.style.removeProperty('--team-glass-wall');
  sheet.classList.remove('teamGlassWall');
 }
}
```

Chamar `syncTeamGlassWall()` na abertura de `openTeamChat()` e, se o painel estiver aberto, imediatamente após `applyAppearance()` na configuração da PWA. A referência mantém a bolha de mídia da candidata HF16 AD Glass como mudança separada, ainda sujeita a teste.
