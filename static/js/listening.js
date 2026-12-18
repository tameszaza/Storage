(() => {
  'use strict';
  const root=document.getElementById('listening');if(!root)return;
  const $=id=>document.getElementById(id), number=new Intl.NumberFormat(), ns='http://www.w3.org/2000/svg';
  let snapshot=null, request=null, generation=0, selectedDay='', unit='seconds', lastUpdated=0, calendarYear=null;
  const text=(tag,value,cls)=>{const el=document.createElement(tag);if(value!==undefined)el.textContent=value;if(cls)el.className=cls;return el;};
  const date=d=>new Date(d+'T12:00:00Z');
  const dayLabel=(d,year=false)=>new Intl.DateTimeFormat(undefined,{timeZone:'UTC',day:'numeric',month:'short',...(year?{year:'numeric'}:{})}).format(date(d));
  const duration=s=>{const minutes=Math.round(Math.max(0,s)/60),h=Math.floor(minutes/60),m=minutes%60;return h?`${number.format(h)} h${m?' '+m+' min':''}`:`${minutes} min`;};
  const plural=(n,s)=>`${number.format(n)} ${s}${n===1?'':'s'}`;
  function tooltip(anchor,message){
    const box=$('listenTooltip');box.textContent=message;box.hidden=false;
    const r=anchor.getBoundingClientRect(),b=box.getBoundingClientRect();
    box.style.left=Math.max(8,Math.min(innerWidth-b.width-8,r.left+r.width/2-b.width/2))+'px';
    box.style.top=(r.top>b.height+14?r.top-b.height-8:Math.min(innerHeight-b.height-8,r.bottom+8))+'px';
  }
  const hideTooltip=()=>{$('listenTooltip').hidden=true;};
  function metricTime(seconds){
    const target=$('listenTime'),m=Math.round(seconds/60),h=Math.floor(m/60);target.replaceChildren();
    if(h){target.append(text('span',number.format(h)),text('small','h'));if(m%60)target.append(text('span',m%60),text('small','min'));}
    else target.append(text('span',m),text('small','min'));
  }
  function change(value,comparison,field){
    if(!comparison.available)return 'Earlier history incomplete';
    if(value===null)return comparison.totals[field]===0?'No plays in prior period':'—';
    return `${value>0?'+':''}${number.format(value)}% vs prior ${comparison.days} ${comparison.days===1?'day':'days'}`;
  }
  function renderMetrics(d){
    const t=d.totals,c=d.comparison;metricTime(t.seconds);
    $('listenPlays').textContent=number.format(t.plays);$('listenTracks').textContent=number.format(t.unique_tracks);
    $('listenStreak').textContent=plural(d.streaks.current,'day');
    $('listenTimeDelta').textContent=change(c.seconds_percent,c,'seconds');
    $('listenPlaysDelta').textContent=change(c.plays_percent,c,'plays');
    $('listenTracksDelta').textContent=change(c.unique_percent,c,'unique_tracks');
    $('listenStreakDelta').textContent='Best: '+plural(d.streaks.longest,'day')+(d.streaks.current_end?' · through '+dayLabel(d.streaks.current_end):'');
  }
  function svg(tag,attrs,value){const el=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))el.setAttribute(k,v);if(value!==undefined)el.textContent=value;return el;}
  function renderTrend(d){
    const target=$('listenTrend'),items=d.trend,w=Math.max(320,target.getBoundingClientRect().width),h=180,left=42,right=8,top=10,bottom=26,usable=w-left-right;
    target.setAttribute('viewBox',`0 0 ${w} ${h}`);target.replaceChildren();const hasUsual=items.some(i=>i.usual_seconds!==null);$('listenUsualKey').hidden=!hasUsual;
    const maximum=Math.max(1,...items.map(x=>Math.max(x.seconds,x.usual_seconds||0))),step=maximum>10800?3600:maximum>3600?1800:maximum>1800?900:300;
    const ceiling=Math.max(step,Math.ceil(maximum/step)*step),plotHeight=h-top-bottom;
    const y=value=>top+plotHeight*(1-value/ceiling),x=i=>left+(i+.5)*usable/items.length;
    for(const fraction of [0,.5,1]){
      const value=ceiling*fraction;target.append(svg('line',{x1:left,y1:y(value),x2:w-right,y2:y(value),class:'listen-gridline'}));
      target.append(svg('text',{x:left-8,y:y(value)+4,'text-anchor':'end'},value>=3600?number.format(Math.round(value/360)/10)+'h':Math.round(value/60)+'m'));
    }
    const barWidth=Math.max(.7,usable/items.length*.62);
    items.forEach((item,i)=>{
      if(!item.tracked)return;
      const bar=svg('rect',{x:x(i)-barWidth/2,y:y(item.seconds),width:barWidth,height:Math.max(item.seconds?1:0,plotHeight*item.seconds/ceiling),rx:1,class:'listen-bar'});
      const description=dayLabel(item.date,true)+'\n'+duration(item.seconds)+' · '+plural(item.plays,'play')+(item.usual_seconds!==null?'\nUsual '+duration(item.usual_seconds):'');
      bar.append(svg('title',{},description));bar.addEventListener('mouseenter',()=>tooltip(bar,description));bar.addEventListener('mouseleave',hideTooltip);bar.addEventListener('click',()=>selectDay(item.date));target.append(bar);
    });
    if(hasUsual)target.append(svg('path',{d:items.map((v,i)=>(i?'L':'M')+x(i).toFixed(2)+','+y(v.usual_seconds||0).toFixed(2)).join(' '),class:'listen-usual-line','pointer-events':'none'}));
    const indices=[...new Set([0,Math.floor((items.length-1)/2),items.length-1])];
    indices.forEach(i=>target.append(svg('text',{x:x(i),y:h-4,'text-anchor':i===0?'start':i===items.length-1?'end':'middle'},dayLabel(items[i].date))));
    const peak=items.reduce((a,b)=>a.seconds>b.seconds?a:b,items[0]);
    $('listenTrendSummary').textContent=`${duration(d.totals.seconds)} estimated across ${d.range.days} ${d.range.days===1?'day':'days'}. ${d.totals.plays?`Most time on ${dayLabel(peak.date,true)}: ${duration(peak.seconds)}.`:'No recorded plays in this range.'} ${hasUsual?'Dashed line: average for the same weekday in the preceding period.':'Not enough earlier history for a comparison.'}`;
  }
  function renderCalendar(d){
    const focused=document.activeElement?.dataset?.date;
    hideTooltip();const target=$('listenCalendar'),months=$('listenMonths'),data=d.calendar,fragment=document.createDocumentFragment(),labels=document.createDocumentFragment();
    const values=data.days.filter(day=>day.tracked&&day[unit]>0).map(day=>day[unit]).sort((a,b)=>a-b);
    const cutoffs=[.25,.5,.75].map(q=>values[Math.max(0,Math.ceil(values.length*q)-1)]||0);
    const level=day=>!day[unit]?0:day[unit]<=cutoffs[0]?1:day[unit]<=cutoffs[1]?2:day[unit]<=cutoffs[2]?3:4;
    const descriptions=['No recorded plays',...cutoffs.map(v=>'Up to '+(unit==='seconds'?duration(v):plural(v,'play'))),'Above '+(unit==='seconds'?duration(cutoffs[2]):plural(cutoffs[2],'play'))];
    document.querySelectorAll('.listen-scale i').forEach((el,i)=>el.title=descriptions[i]);
    const offset=date(data.days[0].date).getUTCDay(),weeks=Math.ceil((offset+data.days.length)/7);
    target.replaceChildren();months.replaceChildren();months.style.gridTemplateColumns=`repeat(${weeks},var(--listen-cell))`;
    $('listenCalendarTitle').textContent=data.year+' listening calendar';
    for(let i=0;i<offset;i++){const blank=text('span',undefined,'listen-day blank');blank.setAttribute('aria-hidden','true');fragment.append(blank);}
    let lastMonth=-1,focusSet=false;
    data.days.forEach((day,i)=>{
      const month=date(day.date).getUTCMonth();
      if(month!==lastMonth){const label=text('span',new Intl.DateTimeFormat(undefined,{month:'short',timeZone:'UTC'}).format(date(day.date)));label.style.gridColumn=(Math.floor((i+offset)/7)+1).toString();labels.append(label);lastMonth=month;}
      const button=text('button',undefined,'listen-day');button.type='button';button.dataset.date=day.date;button.dataset.level=level(day);button.tabIndex=-1;
      button.classList.toggle('untracked',!day.tracked&&!day.future);button.classList.toggle('future',day.future);button.classList.toggle('in-period',day.in_period);button.classList.toggle('selected',day.date===selectedDay);button.setAttribute('aria-pressed',String(day.date===selectedDay));
      const description=dayLabel(day.date,true)+'\n'+(day.future?'Future date':!day.tracked?'No recorded history':duration(day.seconds)+' · '+plural(day.plays,'play'));
      button.setAttribute('aria-label',description.replaceAll('\n',': '));button.disabled=!day.tracked||day.future;
      if(!button.disabled&&(!focusSet||day.date===selectedDay)){if(focusSet)fragment.querySelector('[tabindex="0"]').tabIndex=-1;button.tabIndex=0;focusSet=true;}
      button.addEventListener('mouseenter',()=>tooltip(button,description));button.addEventListener('mouseleave',hideTooltip);button.addEventListener('focus',()=>tooltip(button,description));button.addEventListener('blur',hideTooltip);button.addEventListener('click',()=>selectDay(day.date));fragment.append(button);
    });
    months.append(labels);target.append(fragment);
    if(focused)target.querySelector('[data-date="'+focused+'"]')?.focus({preventScroll:true});
    $('listenCalendarSummary').textContent=plural(data.active_days,'active day')+' · Longest streak '+plural(data.longest_streak,'day');
    if(calendarYear!==data.year){calendarYear=data.year;requestAnimationFrame(()=>{const rail=$('listenCalendarRail'),last=target.querySelector('.in-period:last-of-type');if(rail.scrollWidth>rail.clientWidth){const current=target.querySelector('[data-date="'+d.range.end+'"]')||last;rail.scrollLeft=current?current.offsetLeft-rail.clientWidth+60:rail.scrollWidth;}});}
  }
  function rankings(d){
    const streaks=$('listenStreakList'),artists=$('listenArtistList');streaks.replaceChildren();artists.replaceChildren();
    function row(item,i){
      const li=text('li'),copy=text('span',undefined,'listen-rank-copy'),value=text('span',undefined,'listen-rank-value');
      copy.append(text('strong',item.name));
      value.append(text('span',duration(item.seconds)));
      value.append(text('small',plural(item.plays,'play')));
      li.append(text('span',i+1,'listen-rank-number'),copy,value);return li;
    }
    d.streaks.runs.forEach((run,i)=>{
      const li=text('li'),copy=text('span',undefined,'listen-rank-copy'),value=text('span',undefined,'listen-rank-value');
      copy.append(text('strong',run.start===run.end?dayLabel(run.end,true):dayLabel(run.start,true)+' – '+dayLabel(run.end,true)));
      value.append(text('span',plural(run.days,'day')),text('small',run.start===d.streaks.current_start&&run.end===d.streaks.current_end?'Current':'Completed'));
      li.append(text('span',i+1,'listen-rank-number'),copy,value);streaks.append(li);
    });
    d.artists.forEach((item,i)=>artists.append(row(item,i)));
    if(!d.streaks.runs.length)streaks.append(text('li','No recorded listening days through this date.','listen-rank-empty'));
    if(!d.artists.length)artists.append(text('li','Artists will appear with your recorded plays.','listen-rank-empty'));
  }
  function options(d){
    const range=$('listenRange'),choices=[['30d','Last 30 days'],['90d','Last 90 days'],...d.years.map(y=>[String(y),String(y)])];
    if(range.options.length!==choices.length){const value=range.value;range.replaceChildren(...choices.map(([v,t])=>new Option(t,v)));range.value=value;}
    $('listenListenerField').hidden=d.listeners.length<2;
    const users=$('listenListener');if(users.options.length!==d.listeners.length+1){const value=users.value;users.replaceChildren(new Option('All listeners',''),...d.listeners.map(u=>new Option(u.name,u.id)));users.value=value;}
  }
  function render(d){
    options(d);$('listenContent').hidden=false;root.setAttribute('aria-busy','false');root.classList.remove('is-updating');$('listenStatus').classList.remove('is-error');
    $('listenStatus').textContent=(selectedDay?dayLabel(selectedDay,true):dayLabel(d.range.start)+' – '+dayLabel(d.range.end,true))+' · '+d.timezone;
    $('listenClearDay').hidden=!selectedDay;renderMetrics(d);renderTrend(d);renderCalendar(d);rankings(d);
    $('listenCoverage').textContent=d.history_since?`Recorded plays since ${dayLabel(d.history_since,true)}. Listening time uses track lengths.`:'No listening history yet. Play music with scrobbling enabled in your client.';
    if(d.unknown_duration_plays)$('listenCoverage').textContent+=' '+plural(d.unknown_duration_plays,'play')+' without track length.';
  }
  async function load(){
    const id=++generation;request?.abort();request=new AbortController();const controller=request;const timer=setTimeout(()=>controller.abort(),15000);
    const query=new URLSearchParams({range:$('listenRange').value,playlist:$('listenPlaylist').value,listener:$('listenListener').value});if(selectedDay)query.set('day',selectedDay);
    root.setAttribute('aria-busy','true');root.classList.add('is-updating');$('listenStatus').textContent='Updating listening history…';hideTooltip();
    try{
      const response=await fetch(root.dataset.endpoint+'?'+query,{credentials:'same-origin',cache:'no-store',signal:controller.signal});
      if(response.redirected)throw Error('Your session expired. Reload to sign in.');
      const d=await response.json();if(id!==generation)return;if(!response.ok)throw Error(d.error||'Listening data could not be loaded.');
      if(!d.available){$('listenContent').hidden=true;throw Error(d.reason||'Listening history is unavailable.');}
      snapshot=d;lastUpdated=Date.now();render(d);
    }catch(error){
      if(id!==generation)return;
      $('listenContent').hidden=true;$('listenClearDay').hidden=!selectedDay;$('listenStatus').classList.add('is-error');$('listenStatus').textContent=error.name==='AbortError'?'Listening history took too long. Use Refresh to try again.':error.message;
    }finally{clearTimeout(timer);if(id===generation){root.setAttribute('aria-busy','false');root.classList.remove('is-updating');}}
  }
  function selectDay(value){selectedDay=value;load();}
  $('listenFilters').addEventListener('submit',e=>e.preventDefault());
  for(const id of ['listenRange','listenPlaylist','listenListener'])$(id).addEventListener('change',()=>{selectedDay='';load();});
  $('listenRefresh').addEventListener('click',load);$('listenClearDay').addEventListener('click',()=>{selectedDay='';load();});
  document.querySelectorAll('input[name="listenUnit"]').forEach(input=>input.addEventListener('change',()=>{unit=input.value;if(snapshot)renderCalendar(snapshot);}));
  $('listenCalendar').addEventListener('keydown',event=>{
    const moves={ArrowUp:-1,ArrowDown:1,ArrowLeft:-7,ArrowRight:7};if(!(event.key in moves))return;
    const buttons=[...$('listenCalendar').querySelectorAll('button')],index=buttons.indexOf(event.target);if(index<0)return;event.preventDefault();
    let next=index+moves[event.key];while(next>=0&&next<buttons.length&&buttons[next].disabled)next+=moves[event.key];
    if(buttons[next]){buttons.forEach(b=>b.tabIndex=-1);buttons[next].tabIndex=0;buttons[next].focus();}
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')hideTooltip();});
  document.addEventListener('visibilitychange',()=>{hideTooltip();if(!document.hidden&&Date.now()-lastUpdated>60000)load();});
  let resizeFrame;addEventListener('resize',()=>{hideTooltip();cancelAnimationFrame(resizeFrame);resizeFrame=requestAnimationFrame(()=>{if(snapshot&&!$('listenContent').hidden)renderTrend(snapshot);});});$('listenCalendarRail').addEventListener('scroll',hideTooltip,{passive:true});
  load();
})();
