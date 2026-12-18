/* Native, finite interaction motion. No polling, network calls or content hiding. */
(() => {
 'use strict';
 // Bootstrap backdrops are body children. Keep dialogs at the same stacking level.
 function mountModal(element){if(element?.matches('.modal')&&element.parentElement!==document.body)document.body.append(element);}
 function mountModals(){document.querySelectorAll('#mainContent .modal').forEach(mountModal);}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mountModals,{once:true});else mountModals();
 document.addEventListener('show.bs.modal',event=>mountModal(event.target));

 // Keep the current section visible in the compact, horizontally scrolling navigation.
 function revealSection(){const active=document.querySelector('.section-nav [aria-current=page]');if(active){const nav=active.parentElement;nav.scrollLeft=Math.max(0,active.offsetLeft-nav.offsetLeft-16);}}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',revealSection,{once:true});else revealSection();

 const root=document.documentElement,media=matchMedia('(prefers-reduced-motion: reduce)');
 const active=new Set(),seen=new Set(),metrics=new WeakMap(),states=new Map(),openingModals=new WeakSet(),dismissAfterOpen=new WeakSet();
 let preference='system',frame=0,navTimer=0,viewTimer=0,started=false;
 const queue=new Set();
 const reduced=()=>root.dataset.motion==='reduced';
 function readPreference(){try{return localStorage.getItem('workspace-motion')==='reduced'?'reduced':'system';}catch(_){return 'system';}}
 function applyPreference(next=preference){
  preference=next==='reduced'?'reduced':'system';root.dataset.motion=preference==='reduced'||media.matches?'reduced':'full';
  document.querySelectorAll('[data-set-motion]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.setMotion===preference)));
  if(reduced()){for(const animation of active)animation.cancel();
   // CSS timing changes do not retime an already-running transition. Finish it now.
   for(const animation of document.getAnimations())if('transitionProperty' in animation){try{animation.finish();}catch(_){}}
  }
 }
 function visible(el){if(!el?.isConnected||el.hidden||!el.getClientRects().length)return false;const box=el.getBoundingClientRect();return box.bottom>0&&box.top<innerHeight+24&&box.right>0&&box.left<innerWidth;}
 function play(el,frames,options={}){
  if(reduced()||document.hidden||!visible(el)||!el.animate||active.size>=20)return;
  const animation=el.animate(frames,{duration:220,easing:'cubic-bezier(.2,.75,.25,1)',...options});active.add(animation);
  const done=()=>active.delete(animation);animation.onfinish=done;animation.oncancel=done;
 }
 function enter(el,delay=0){if(el?.getBoundingClientRect().height>innerHeight*1.5)return;play(el,[{opacity:.2,translate:'0 7px'},{opacity:1,translate:'0 0'}],{delay,duration:240});}
 function update(el){play(el,[{opacity:.55},{opacity:1}],{duration:240});}
 function setState(key,value){states.set(key,value);if(states.size>256)states.delete(states.keys().next().value);}
 function remember(key){if(seen.has(key))return false;seen.add(key);if(seen.size>512)seen.delete(seen.values().next().value);return true;}
 function scan(container){
  if(!container?.isConnected)return;
  if(container.id==='serviceList'){
   let count=0;for(const row of container.querySelectorAll('[data-container]')){
    const key='service:'+row.dataset.container,state=row.querySelector('.service-state>span')?.textContent||'';
    if(!states.has(key)){if(count++<6)enter(row,count*20);}else if(states.get(key)!==state)update(row);
    setState(key,state);
   }return;
  }
  if(container.id==='activityTasks'){
   let count=0;for(const row of container.querySelectorAll('[data-task]')){
    const key='task:'+row.dataset.task,state=row.querySelector('.activity-pill')?.textContent||'';
    if(!states.has(key)){if(count++<6)enter(row,count*20);}else if(states.get(key)!==state)update(row.querySelector('summary')||row);
    setState(key,state);
   }return;
  }
  if(container.id==='chatMessages'){
   const messages=[...container.querySelectorAll('[data-message-id]')].slice(-8);
   for(const message of messages)if(remember('message:'+message.dataset.messageId))enter(message);
   return;
  }
  if(container.id==='activityEvents'){
   let count=0;for(const event of container.querySelectorAll('li')){
    const key='event:'+(event.querySelector('time')?.dateTime||'')+event.textContent;
    if(remember(key)&&count++<4)enter(event,count*15);
   }return;
  }
  if(container.id==='listenContent'&&!container.hidden){
   const signature=['listenTime','listenPlays','listenStreak','listenTracks'].map(id=>document.getElementById(id)?.textContent).join('|');
   if(states.get('listening')!==signature){update(container.querySelector('.listen-metrics'));enter(document.getElementById('listenTrend'));setState('listening',signature);}return;
  }
  if(['selectionBar','uploadQueue','imagePreviews'].includes(container.id)&&!container.hidden){
   const signature=container.textContent;if(states.get(container.id)!==signature){enter(container);setState(container.id,signature);}
  }
 }
 function schedule(container){queue.add(container);if(frame)return;frame=requestAnimationFrame(()=>{frame=0;for(const el of queue)scan(el);queue.clear();});}
 function observe(container,subtree=false){
  if(!container)return;
  new MutationObserver(()=>schedule(container)).observe(container,{childList:true,subtree,attributes:true,attributeFilter:['hidden','aria-busy']});
  scan(container);
 }
 function clearNavigation(){clearTimeout(navTimer);document.getElementById('uiRouteProgress')?.setAttribute('hidden','');const status=document.getElementById('uiRouteStatus');if(status)status.textContent='';}
 function routeIntent(event){
  if(event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  const link=event.target.closest('.sidebar-link,.music-view-tabs a,.activity-back,.settings-back,.settings-nav a,.sidebar-brand,.admin-titlebar a,.section-nav a,.page-heading a,.file-card[data-is-dir="1"] .file-main');
  if(!link||link.target==='_blank'||link.hasAttribute('download'))return;
  const url=new URL(link.href,location.href);
  if(url.origin!==location.origin||url.pathname===location.pathname&&url.search===location.search)return;
  setTimeout(()=>{if(event.defaultPrevented)return;clearNavigation();navTimer=setTimeout(()=>{document.getElementById('uiRouteProgress')?.removeAttribute('hidden');const status=document.getElementById('uiRouteStatus');if(status)status.textContent='Opening '+link.textContent.trim()+'.';},180);},0);
 }
 function fileViewFlip(event){
  if(!event.target.closest('#viewToggleBtn')||reduced())return;
  const cards=[...document.querySelectorAll('.file-card')].filter(visible).slice(0,16),before=new Map(cards.map(card=>[card,card.getBoundingClientRect()]));
  const browser=document.getElementById('fileBrowser');if(browser)browser.dataset.uiViewSwitching='true';clearTimeout(viewTimer);
  requestAnimationFrame(()=>{for(const [card,old] of before){const box=card.getBoundingClientRect(),x=old.left-box.left,y=old.top-box.top;if(Math.abs(x)+Math.abs(y)>1)play(card,[{translate:`${x}px ${y}px`},{translate:'0 0'}],{duration:260});}viewTimer=setTimeout(()=>{if(browser)delete browser.dataset.uiViewSwitching;},280);});
 }
 function boot(){
  if(started)return;started=true;applyPreference(readPreference());root.dataset.uiReady='true';
  const main=document.getElementById('mainContent');
  if(main){[...main.children].filter(el=>visible(el)&&!el.matches('script,style,dialog,.modal')).slice(0,6).forEach((el,i)=>enter(el,Math.min(i*25,100)));}
  for(const id of ['serviceList','activityTasks','chatMessages','activityEvents','listenContent','selectionBar','uploadQueue','imagePreviews'])observe(document.getElementById(id),['serviceList','activityTasks','listenContent'].includes(id));
  const metricNodes=document.querySelectorAll('#cpuUsage,#memoryUsage,#diskUsage,#listenTime,#listenPlays,#listenStreak,#listenTracks,.disk-summary-card>span');
  for(const el of metricNodes){metrics.set(el,el.textContent);new MutationObserver(()=>{if(el.textContent===metrics.get(el))return;metrics.set(el,el.textContent);if(!el.closest('#listenContent'))update(el);}).observe(el,{subtree:true,childList:true,characterData:true});}
  document.addEventListener('click',fileViewFlip,true);
  document.addEventListener('click',event=>{
   routeIntent(event);
   const preferenceButton=event.target.closest('[data-set-motion]');if(preferenceButton){try{localStorage.setItem('workspace-motion',preferenceButton.dataset.setMotion);}catch(_){}applyPreference(preferenceButton.dataset.setMotion);}
   if(event.target.closest('#themeToggle,[data-set-theme]'))play(document.getElementById('themeIcon'),[{rotate:'-65deg',opacity:.3},{rotate:'0deg',opacity:1}],{duration:220});
  });
  document.addEventListener('toggle',event=>{if(event.target.matches('details[open]'))[...event.target.children].filter(child=>child.tagName!=='SUMMARY').slice(0,3).forEach(el=>enter(el));},true);
  document.addEventListener('show.bs.modal',event=>openingModals.add(event.target));
  document.addEventListener('shown.bs.modal',event=>{openingModals.delete(event.target);if(dismissAfterOpen.has(event.target)){dismissAfterOpen.delete(event.target);window.bootstrap?.Modal.getInstance(event.target)?.hide();}});
  document.addEventListener('keydown',event=>{if(event.key!=='Escape')return;clearNavigation();
   // These ordinary editing dialogs remain dismissible during their entry animation.
   const modal=document.querySelector('#newFolderModal.show,#newTextModal.show,#addPlaylist.show');
   if(modal){if(openingModals.has(modal))dismissAfterOpen.add(modal);else window.bootstrap?.Modal.getInstance(modal)?.hide();}
  });
  document.addEventListener('visibilitychange',()=>{if(document.hidden){for(const animation of active)animation.cancel();clearNavigation();}});
  addEventListener('pageshow',clearNavigation);addEventListener('pagehide',clearNavigation);
  media.addEventListener('change',()=>applyPreference());addEventListener('storage',event=>{if(event.key==='workspace-motion')applyPreference(readPreference());});
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
})();
