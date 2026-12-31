'use strict';
// The seven Fred chapters supply the staging. Every control comes from the user's UI kit.
document.querySelector('#library').textContent=window.PortraitCSS;
window.PortraitMedia={};
const root=document.querySelector('#scene'), W=innerWidth, H=innerHeight;
const V=Math.min(W,H)/100, tall=H>W, cx=W/2, cy=H*(tall?.426:.447);
const clamp=x=>Math.min(1,Math.max(0,x)), mix=(a,b,p)=>a+(b-a)*p;
const smooth=x=>clamp(x)**3*(10+clamp(x)*(-15+6*clamp(x)));
const ease=x=>1-(1-clamp(x))**4, prog=(t,at,d=500)=>smooth((t-at)/d);
let s,draw,refs,active,hosts;
function make(name,cls,parent=root,txt=''){
 const n=document.createElement(name);n.className=cls;if(txt)n.textContent=txt;parent.append(n);return n;
}
function layer(cls,txt){return make('div','layer '+cls,root,txt)}
function pos(el,x,y,w,h,z=1,a=1,deg=0){
 if(w!=null)el.style.width=w+'px';if(h!=null)el.style.height=h+'px';
 el.style.left=x+'px';el.style.top=y+'px';el.style.transform='translate(-50%,-50%) scale('+z+') rotate('+deg+'deg)';el.style.opacity=clamp(a);
}
function mount(parent,id,props){
 const host=make('div','',parent);
 const control=VideoUI.mount(host,id,props);refs.push(id);hosts.push(host);
 let key=JSON.stringify(props);
 return p=>{let k=JSON.stringify(p);if(k!==key){key=k;control.replace(p)}};
}
function img(parent,url){const el=make('img','',parent);el.src=url;return el}
function cursor(){
 const arrow=layer('cursor'), ring=layer('ring');
 arrow.innerHTML='<svg viewBox="0 0 40 50"><path fill="#101016" stroke="white" stroke-linejoin="round" stroke-width="2.3" d="M3 2 L35 29 L22 29 L30 44 L22 48 L14 32 L3 41Z"/></svg>';
 return (x,y,t,at)=>{
  const d=t-at,k=1-prog(t,at-520,520),press=1-.19*Math.exp(-Math.pow(d/68,2));
  pos(arrow,x+1.65*V+k*13*V,y+2.2*V+k*8*V,null,null,press,prog(t,at-580,130)*(1-prog(t,at+140,210)));
  pos(ring,x,y,null,null,.14+ease(d/400),d<0?0:1-clamp(d/400));
 }
}
function clampText(node,maxPx,base){
 node.style.fontSize=base+'px';
 if(node.scrollWidth>maxPx)node.style.fontSize=(base*maxPx/node.scrollWidth)+'px'
}
function promptLine(){
 const pill=layer('strip'),group=make('div','',pill);
 const state=value=>({label:'',placeholder:'',disabled:false,value});
 const update=mount(group,'text-field',state(s.label));
 make('span','go',pill,'↑');
 return {pill,write(value){update(state(value));group.querySelector('input').style.width=(Math.max(1,[...value].length)+.24)+'em'}};
}
function chain(){
 const bar=promptLine(),n=s.objects.length;
 const photos=s.objects.map((obj,i)=>{
   const panel=layer('choice');const photo=img(panel,obj.photo);
   const name=make('div','name',panel,obj.name),check=make('div','check',panel,'✓');
   return {panel,photo,name,check};
 });
 const ask=s.beats.find(e=>e.action==='spread'),select=s.beats.find(e=>e.action==='choose');
 const toggle=s.beats.find(e=>e.action==='toggle'),apply=s.beats.find(e=>e.action==='press');
 const chosen=select?.index, firstFocus=s.beats.find(e=>e.action==='focus');
 const controls=layer('well controls'),point=cursor();
 const receipt=apply&&layer('confirm','✓  已'+apply.label);
 const swData=on=>({label:toggle.label,on}),btnData=pressed=>({label:apply.label,done:'已'+apply.label,pressed,disabled:false});
 const sw=toggle&&mount(controls,'switch',swData(!toggle.on)),button=apply&&mount(controls,'button',btnData(false));
 const prompt=ask&&ask.anchor, intro=Math.min(1420,Math.max(490,(firstFocus?.at-s.start_ms||1900)*.41));
 const start=s.start_ms;
 const split=ask?start+intro:start-390;
 const panelWidth=W*(tall?.904:.864),gap=2.2*V;
 const cols=tall&&n>=3?2:n,rows=Math.ceil(n/cols);
 const w=(panelWidth-gap*(cols-1))/cols,h=Math.min(H*(tall?.48:.55)/rows,w*(tall?1.45:.88));
 const heading=tall?H*.124:H*.135, y0=H*(tall?.456:.501);
 const askWidth=Math.min(.88*W,Math.max(.54*W,(s.label.length*3.28+14)*V));
 const startY=H*.387;
 const tint=(p)=>'rgb('+[255-238*p,255-238*p,255-233*p].join(',')+')';
 return t=>{
   const open=prog(t,split,640),printed=prompt?Math.round(clamp((t-start)/intro)*s.label.length):s.label.length;
   bar.write(s.label.slice(0,Math.min(s.label.length,printed+1)));
   bar.pill.style.fontSize=Math.min(3.7*V,(askWidth-12*V)/Math.max(1,s.label.length))+'px';
   const confirmed=select?prog(t,select.at,545):0;
   const mode=toggle?prog(t,toggle.at,400):0,sent=apply?prog(t,apply.at+110,545):0;
   const dark=toggle&&toggle.on&&/暗|深色|夜间|dark/i.test(toggle.label)?mode:0;
   root.style.background=tint(dark);root.classList.toggle('inverse',dark>.5);
   root.style.color=dark>.5?'white':'#101014';
   const returnToSet=select?prog(t,select.at-860,500)*(1-prog(t,select.at,515)):0;
   pos(bar.pill,cx,mix(startY,heading,open)-confirmed*H*.042,askWidth,null,1-.06*confirmed,1-sent);
   if(receipt)pos(receipt,cx,H*.121,null,null,.9+.1*sent,prog(sent,.84,.16));
   let weights=s.objects.map(()=>0);
   for(const beat of s.beats){
     if(beat.at>t)break;
     if(beat.action==='focus'||beat.action==='choose'){
       const q=prog(t,beat.at,515);
       weights=weights.map((v,i)=>mix(v,+(i===beat.index),q));
     }
   }
   photos.forEach(({panel,photo,name,check},i)=>{
     const row=Math.floor(i/cols),col=i%cols;
     const ox=cols===2&&n===3&&i===2?0:(col-(cols-1)/2)*(w+gap);
     const oy=(row-(rows-1)/2)*(h+gap);
     const appear=prog(t,split+i*78,545),f=weights[i]*(1-returnToSet),other=weights.reduce((a,b)=>a+b,0)*(1-returnToSet)-f;
     const wide=(tall?.877*W:Math.min(W*.74,H*1.36));
     const focusHeight=tall?Math.min(H*.51,W*.91):H*.536;
     let x=mix(cx+ox*.12,cx+ox,appear);
     let y=mix(startY+10*V,y0+oy,appear);
     x=mix(x,cx,f)+(ox<0?-1:1)*other*(tall?.17:.22)*W;
     y=mix(y,H*(tall?.449:.48),f);
     const bigW=mix(w,wide,f),bigH=mix(h,focusHeight,f);
     const selected=chosen===i;
     if(selected)y-=confirmed*H*.026;
     const full=selected?sent:0;
     pos(panel,mix(x,cx,full),mix(y,H*.5,full),mix(bigW,W+3,full),mix(bigH,H+3,full),
         mix(.72,1,appear)*(1-.14*other),appear*(1-other)*(selected?1:1-confirmed),
         (1-appear)*(i-(n-1)/2)*4);
     panel.style.zIndex=String(2+Math.round(10*f));
     panel.classList.toggle('active',f>.48);
     panel.style.borderRadius=(1-full)*2.35+'vmin';
     panel.style.overflow='hidden';
     photo.style.transform='scale('+(1+.04*f+.03*open)+')';
     name.style.opacity=1-prog(full,0,.21);
     check.style.opacity=selected?confirmed*(1-prog(full,0,.21)):0;
     check.style.transform='scale('+(selected?.45+.55*confirmed:0)+')';
   });
   const ctrl=toggle||apply;
   if(ctrl){
      const arrive=prog(t,ctrl.at-980,540)*(1-prog(sent,0,.27));
      pos(controls,cx,H*(tall?.748:.797)+V*3*(1-arrive),W*(tall?.89:.61),null,1,arrive);
      if(sw)sw(swData(t>=toggle.at?toggle.on:!toggle.on));
      if(button)button(btnData(t>=apply.at));
      controls.style.zIndex='24';
   }
   if(select&&t<select.at+490)point(cx+Math.min(.23*W,.36*H),y0-H*.11,t,select.at);
   else if(ctrl){
      const target=apply&&t>apply.at-720?apply:ctrl;
      const node=controls.querySelector(target===toggle?'[role=switch]':'[data-part=button] button');
      if(node){let b=node.getBoundingClientRect();point(b.x+b.width*.65,b.y+b.height*.56,t,target.at)}
   }else point(0,0,-2000,0);
 };
}
function panelShot(){
 const center=layer('well loose'),id=s.component;
 const action=s.trigger_ms,stop=s.settle_ms;
 const ptr=cursor();
 const swap=v=>JSON.parse(JSON.stringify(v),(k,x)=>x==='@asset'?s.photo:x==='@after_asset'?s.after:x);
 const txt=s.value||'••••••••';
 const params=t=>{
   const hit=t>=action, k=clamp((t-action)/Math.max(1,stop-action));
   if(s.kind==='input')return {label:s.label,value:txt.slice(0,Math.ceil(txt.length*k)),placeholder:'',disabled:false};
   if(s.kind==='press')return {label:s.label,done:'已'+s.label,pressed:hit,disabled:false};
   if(s.kind==='toggle')return {label:s.label,on:hit?s.on:!s.on};
   if(s.kind==='count'){
     const a=s.items[0],b=s.items.at(-1);
     const p=prog(t,s.anchor_end_ms,Math.max(100,stop-s.anchor_end_ms));
     const precision=Math.max(...s.items.map(x=>(String(x).split('.')[1]||'').length));
     return {label:s.label,value:s.items.length>1?mix(+a,+b,p).toFixed(precision):a,unit:s.unit,note:''};
   }
   return swap(hit?s.afterProps:s.before)
 };
 let paper;
 if(s.photo&&s.kind!=='library'){
   paper=layer('fullphoto');img(paper,s.photo);
   paper.style.zIndex='1';center.style.zIndex='2'
 }
 const generic=s.kind==='library';
 if(generic){
    center.className='simple rp-frame';
    ptr(0,0,-2000,0);
 }
 else if(s.kind!=='count')center.classList.add('form');
 const update=mount(center,id,params(-1));
 const gauge=s.kind==='count'&&s.items.length===2?layer('track'):null;
 const bar=gauge&&make('div','bar',gauge);
 return t=>{
   update(params(t));
   let enter=ease((t-s.start_ms)/430),q=prog(t,action,420);
   if(generic){
     const piece=center.querySelector('.vu-piece');
     const width=Math.max(piece.offsetWidth,piece.scrollWidth),height=Math.max(piece.offsetHeight,piece.scrollHeight);
     const z=Math.min(W*.91/width,H*.673/height,3.1*V/17)*(.94+.06*enter+.014*Math.sin(q*Math.PI));
     center.style.transform='translate('+(cx-width*z/2)+'px,'+(cy-height*z/2)+'px) scale('+z+')';
     return;
   }
   if(paper)pos(paper,cx,cy*.81,W*.88,H*.59,.96+.04*enter);
   const scale=Math.min(W*.9/center.offsetWidth,H*.53/center.offsetHeight,1.16);
   pos(center,cx,paper?H*.682:cy+(.5-enter)*3*V,null,null,scale*(.96+.04*enter+.025*q));
   if(gauge){pos(gauge,cx,H*.605,55*V,null);bar.style.width=100*prog(t,s.anchor_end_ms,Math.max(100,stop-s.anchor_end_ms))+'%'}
   const node=center.querySelector('input,button');
   if(node){const r=node.getBoundingClientRect();ptr(r.left+r.width*(s.kind==='input'?.15:.78),r.top+r.height*.55,t,action)}
   else ptr(0,0,-2000,0)
 };
}
function photoShot(){
 const panel=layer('fullphoto'), host=make('div','',panel);
 const props=on=>({image:s.photo,credit:'',items:[s.label],points:[s.point],active:0,showPin:on});
 const update=mount(host,'fred-pins',props(false));let last=false;
 const tag=layer('tag',s.label),pin=layer('dot'),leader=layer('guide');
 return t=>{
    const q=prog(t,s.trigger_ms,490),p=clamp((t-s.start_ms)/(s.end_ms-s.start_ms));
    if(last!==(t>=s.trigger_ms)){last=!last;update(props(last))}
    const picture=host.querySelector('img');
    if(!picture)throw Error('缺少主画面');
    Object.assign(picture.style,{position:'absolute',inset:'0',width:'100%',height:'100%',objectFit:'cover',transform:'scale('+(1+p*.085)+')',transformOrigin:s.point.join('% ')+'%'});
    for(let el=picture.parentElement;el&&el!==panel;el=el.parentElement)Object.assign(el.style,{position:'static',width:'100%',height:'100%',maxWidth:'none',maxHeight:'none',overflow:'hidden',border:'none',padding:'0',margin:'0'});
    host.querySelectorAll('button,.fr-pin,.fr-landmarks~*').forEach(n=>n.hidden=true);
    const ww=tall?W*.907:Math.min(W*.88,H*1.39),hh=H*(tall?.71:.708),z=.88+.12*q;
    pos(panel,cx,cy,ww,hh,z);
    const atX=cx+ww*z*(s.point[0]/100-.5),atY=cy+hh*z*(s.point[1]/100-.5);
    const tx=atX+(atX>cx?-1:1)*16*V,ty=atY+(atY>cy?-1:1)*11*V;
    const length=Math.hypot(tx-atX,ty-atY)*q;
    leader.style.background='#fff';leader.style.boxShadow='0 .2vmin .45vmin #0007';
    leader.style.left=atX+'px';leader.style.top=atY+'px';leader.style.width=length+'px';
    leader.style.transform='rotate('+Math.atan2(ty-atY,tx-atX)+'rad)';
    pos(pin,atX,atY,2.1*V,2.1*V,q,q);
    pos(tag,Math.max(tag.offsetWidth/2+V,Math.min(W-tag.offsetWidth/2-V,tx)),ty,null,null,.8+.2*q,q);
    tag.style.zIndex='5';
 };
}
function handoff(){
 const pics=[s.photo,s.after],line=layer('guide'),dot=layer('dot'),word=layer('tag',s.label);
 const steps=make('div','steps-root');
 const get=p=>({items:s.items,active:p});
 const upd=mount(steps,'steps',get(0));
 const objs=s.items.map((txt,i)=>{
  if(!pics[i])return null;
  const node=layer('fullphoto');
  img(node,pics[i]);
  return node;
 });
 const packet=layer('tag','→');
 const picture=pics.some(Boolean);
 const dist=tall?W*.486:W*.48;
 const ww=tall?W*.4:Math.min(H*.60,W*.36);
 return t=>{
   let x=clamp((t-s.trigger_ms)/Math.max(450,s.impact_ms+410-s.trigger_ms));
   let q=smooth(x),enter=prog(t,s.start_ms,450);
   const back=s.bidirectional&&x>.5;
   const progress=s.bidirectional?smooth(back?2-2*x:2*x):q;
   pos(line,cx,cy,dist,null,1,enter);pos(dot,cx-dist/2+dist*progress,cy,3.1*V,3.1*V,1,1-q*.25);
   pos(word,cx,cy-(picture?H*.237:19*V),null,null,(.92+.08*enter)*1.25);
   packet.textContent=back?'←':'→';
   packet.style.fontSize='5.7vmin';packet.style.padding='0 1.6vmin';
   packet.style.backgroundColor='#d6c2ff';packet.style.color='#111';
   pos(packet,cx+(.25*dist)*(progress-.5),cy,null,null,.95+.15*Math.sin(x*Math.PI),enter);
   packet.style.zIndex='3';
   upd(get(+(progress>.48)));
   const nodes=steps.querySelectorAll('.vu-step');
   objs.forEach((pictureLayer,i)=>{
     const button=nodes[i];
     const obj=pictureLayer||button;
     button.classList.add('layer',pictureLayer?'tag':'route');
     if(pictureLayer){
       pos(button,cx+(i-.5)*dist,cy+H*.216,null,null,1,enter);
       button.style.zIndex='4'
     }
     pos(obj,cx+(i-.5)*dist,cy,ww,pics[i]?H*.35:18*V,.9+.1*(i?q:1-q));
     obj.style.setProperty('font-size',Math.min(5.5*V,ww*.87/Math.max(1,s.items[i].length))+'px','important');
     obj.classList.toggle('active',i?progress>.48:progress<=.48);
   });
 };
}
window.openShot=async data=>{
 s=data;root.replaceChildren();root.style.background='#fff';root.style.color='#101014';root.className='';
 refs=[];hosts=[];active=0;
 const photos=[s.photo,s.after,...(s.objects||[]).map(x=>x.photo)].filter(Boolean);
 await Promise.all(photos.map(url=>{const i=new Image();i.src=url;return i.decode()}));
 draw=s.kind==='sequence'?chain():s.kind==='photo'?photoShot():
    ['route','steps','compare','transform'].includes(s.kind)?handoff():panelShot();
 draw(s.start_ms);
 await document.fonts.load('700 42px MotionCatalogSC','本期画面');
 await document.fonts.ready;
 if(!refs.length || !hosts.every(host=>host.childElementCount>0))throw Error('UI 组件未能挂载');
 return {id:s.component,ui:[...refs]};
};
window.seek=t=>{
 draw(t);
 const rects=[...root.querySelectorAll('.layer,.simple')].filter(el=>!el.classList.contains('cursor')&&!el.classList.contains('ring')&&+getComputedStyle(el).opacity>.16).map(el=>el.getBoundingClientRect());
 const area=rects.some(r=>r.width>W*.12&&r.height>V*3&&r.x+r.width>0&&r.y+r.height>0&&r.x<W&&r.y<H);
 for(const el of root.querySelectorAll('.steps-root button.route,.steps-root button.tag')){
   const r=el.getBoundingClientRect();
   if(r.left<0||r.right>W||r.top<0||r.bottom>H||parseFloat(getComputedStyle(el).fontSize)<V*2)
     throw Error('交接对象出界或字太小，请缩短名称');
 }
 let rect=[.04,.065,.92,.72];
 if(s.kind==='library'){
   const r=root.querySelector('.simple .vu-piece').getBoundingClientRect();
   rect=[r.x/W,r.y/H,r.width/W,r.height/H];
 }
 return {id:s.component,rect,visible:area,seq:++active};
};
