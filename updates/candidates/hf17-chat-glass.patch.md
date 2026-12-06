# HF17 — patch mínimo de transparência aprovado no ASUS

Aplicar somente na variável `PAGE` do servidor Samsung HF16, no Chat/Links. Base SHA-256: `a8457bf251b6579c64bda898bbd3b0fff951bbfa2777904ee9f2e7df29f289d3`. O artefato completo candidato gerado a partir desse patch tem SHA-256 `433ff520f61638703329819c8017929485824d3aad23e18a7dcd705881375004`.

## CSS — inserir ao final do estilo da PWA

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

## JavaScript — declarar antes de applyAppearance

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

Ao terminar `applyAppearance()`, usar `if(activeSheet===$('teamSheet'))syncTeamGlassWall()`. Em `openTeamChat()`, chamar `syncTeamGlassWall()` tanto quando o painel já estiver aberto quanto após `openSheet('teamSheet')`.

**Escopo:** apenas aparência do Chat/Links. Não incluir wallpaper de laboratório, não mudar player/Playback, API, plugin/EXE, armazenamento, criptografia, autenticação, nem manifesto OTA. O release binário HF17 será publicado separadamente com confirmação no PC Windows.

Ver [documentação ASUS aprovada](../../docs/PWA-CHAT-LINKS-VIDRO-2026-12-04.md).
