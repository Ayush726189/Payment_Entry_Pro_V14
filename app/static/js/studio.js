(() => {
  'use strict';
  const one = s => document.querySelector(s);
  const all = s => document.querySelectorAll(s);
  const root = document.documentElement;
  const body = document.body;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const dark = () => root.dataset.bsTheme === 'dark';
  const csrf = one('meta[name=csrf-token]').content;

  // Keep native forms functional and retain the submit button's action.
  all('form[method=post i]').forEach(form => {
    form.addEventListener('submit', e => {
      if (e.defaultPrevented) return;
      if (form.classList.contains('pending')) { e.preventDefault(); return; }
      form.classList.add('pending');
      setTimeout(() => form.classList.remove('pending'), 7000);
    });
  });
  window.addEventListener('pageshow',()=>all('.pending').forEach(e=>e.classList.remove('pending')));
  all('input[type=password]').forEach(field => {
    const wrapper=document.createElement('span'),button=document.createElement('button');
    wrapper.className='password-field';
    button.type='button';button.className='iconbtn';button.innerHTML='<i class="bi bi-eye"></i>';
    button.setAttribute('aria-label','Show password');
    button.onclick=() => {
      const show=field.type==='password';
      field.type=show?'text':'password';
      button.setAttribute('aria-label',show?'Hide password':'Show password');
      button.firstElementChild.className=show?'bi bi-eye-slash':'bi bi-eye';
    };
    field.before(wrapper);wrapper.append(field,button);
  });
  all('.form-label:not([for])').forEach((label,i) => {
    const field=label.parentElement.querySelector('input:not([type=hidden]),select,textarea');
    if(field){field.id ||= 'control-'+i; label.htmlFor=field.id;}
  });

  const mobile = matchMedia('(max-width:1000px)');
  all('[data-nav]').forEach(button=>button.onclick=()=>{
    body.classList.toggle(mobile.matches?'nav-open':'hide-rail');
    if(body.classList.contains('nav-open'))one('.rail button')?.focus();
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')body.classList.remove('nav-open');});
  mobile.addEventListener('change',()=>body.classList.remove('nav-open','hide-rail'));
  const dialog=one('#searchDialog');
  if(dialog){
    const field=one('#findInput'),matches=one('#matches');
    let timer,sequence=0;
    function result(item){
      const a=document.createElement('a'),tag=document.createElement('small');
      tag.textContent=item.kind;a.textContent=item.title;a.href=item.url;a.append(tag);matches.append(a);
    }
    function search(){
      const id=++sequence;
      clearTimeout(timer);
      matches.replaceChildren();
      const term=field.value.trim().toLowerCase();
      [...all('.rail nav a')].filter(a=>a.textContent.toLowerCase().includes(term)).slice(0,7)
        .forEach(a=>result({url:a.href,title:a.textContent,kind:'Page'}));
      if(term.length<2)return;
      timer=setTimeout(async()=>{
        const search=new URLSearchParams({q:term,area:body.classList.contains('operator')?'admin':'user'});
        try{
          const response=await fetch('/api/find?'+search);
          const items=await response.json();
          if(sequence!==id)return;
          items.forEach(result);
          if(!matches.children.length) matches.textContent='No matching results.';
        }catch{if(sequence===id) matches.textContent='Search unavailable. Refresh and try again.';}
      },175);
    }
    function open(){field.value='';search();dialog.showModal();field.focus();}
    one('#findButton').onclick=open;
    one('[data-close]').onclick=()=>dialog.close();
    field.oninput=search;
    document.addEventListener('keydown',e=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();open();}
      if(!dialog.open)return;
      if(e.key==='Enter'&&document.activeElement===field)matches.firstElementChild?.click();
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();const active=document.activeElement;
        if(active===field)matches.firstElementChild?.focus();
        else (e.key==='ArrowDown'?active.nextElementSibling||field:active.previousElementSibling||field).focus();
      }
    });
  }

  let graph;
  const chart=one('#flow');
  function draw(type='line'){
    if(!chart || !window.Chart)return;
    const data=JSON.parse(one('#flowData').textContent);
    const ink=dark()?'#b1b5cc':'#75798d',grid=dark()?'#33374d':'#ecedf4';
    const brand=getComputedStyle(root).getPropertyValue('--accent').trim();
    const ctx=chart.getContext('2d');
    function series(label,values,color){
      const fill=ctx.createLinearGradient(0,0,0,220);
      fill.addColorStop(0,color+'47');fill.addColorStop(1,color+'02');
      return {label,data:values,borderColor:color,backgroundColor:type==='line'?fill:color,
        borderWidth:type==='line'?2.7:0,fill:type==='line',pointRadius:0,pointHoverRadius:4,
        borderRadius:5,cubicInterpolationMode:'monotone',tension:.4};
    }
    graph?.destroy();
    graph=new Chart(ctx,{type,data:{labels:data.labels,datasets:[
      series('Money in',data.credit,brand),series('Money out',data.debit,'#f38d60')
    ]},options:{responsive:true,maintainAspectRatio:false,
      interaction:{mode:'index',intersect:false},
      animation:!reduced && body.dataset.motion==='yes'?{duration:490}:false,
      plugins:{legend:{display:false},tooltip:{padding:12,callbacks:{
        label:item=>item.dataset.label+'   ₹'+item.parsed.y.toLocaleString('en-IN',{minimumFractionDigits:2})}}},
      scales:{x:{grid:{display:false},border:{display:false},ticks:{color:ink,maxRotation:0,maxTicksLimit:7,font:{family:'DM Sans',size:11}}},
        y:{beginAtZero:true,grid:{color:grid},border:{display:false},ticks:{maxTicksLimit:5,color:ink,padding:9,
        callback:v=>'₹'+Intl.NumberFormat('en-IN',{notation:'compact'}).format(v)}}}
    }});
  }
  draw();
  if(one('#chartStyle'))one('#chartStyle').onclick=e=>{
    const type=graph.config.type==='line'?'bar':'line';
    draw(type);e.currentTarget.firstElementChild.className=type==='line'?'bi bi-bar-chart':'bi bi-graph-up';
  };
  all('[data-demo]').forEach(btn=>btn.onclick=()=>{
    all('[data-demo]').forEach(b=>{b.classList.toggle('selected',b.dataset.demo===btn.dataset.demo);
      b.setAttribute('aria-pressed',String(b.dataset.demo===btn.dataset.demo));});
    all('[data-panel]').forEach(panel=>panel.hidden=panel.dataset.panel!==btn.dataset.demo);
    one('#demoTitle').textContent=['Overview','Transactions','Bank accounts'][Number(btn.dataset.demo)-1];
    if(btn.dataset.demo==='1')graph?.resize();
  });
  const theme=one('#theme');
  if(theme){
    function refresh(){
      theme.firstElementChild.className=dark()?'bi bi-sun':'bi bi-moon';
      if(one('select[name=theme]'))one('select[name=theme]').value=root.dataset.bsTheme;
      draw(graph?.config.type);
    }
    theme.firstElementChild.className=dark()?'bi bi-sun':'bi bi-moon';
    theme.onclick=async()=>{
      const next=dark()?'light':'dark';theme.disabled=true;
      try{
        const r=await fetch('/preferences/theme',{method:'POST',body:new URLSearchParams({theme:next,csrf_token:csrf})});
        if(!r.ok)throw Error();
        root.dataset.bsTheme=(await r.json()).theme;refresh();
      }catch{alert('Theme could not be saved. Refresh the page and try again.');}
      finally{theme.disabled=false;}
    };
  }
  if(!reduced){
    if(one('#particle-canvas')){
      const src=document.createElement('script');src.src='/static/js/particles.js';document.head.append(src);
    }
    fetch('/admin/api/video-for-section/'+body.dataset.section).then(r=>r.json()).then(cfg=>{
      if(!cfg.enabled)return;
      const items=(cfg.items||[cfg]).filter(v=>innerWidth<768?v.mobile_enabled:v.desktop_enabled);
      if(!items.length)return;
      const video=one('#bg-video'),overlay=one('#video-overlay');
      function play(index){
        const item=items[index];
        Object.assign(video,{src:item.url,loop:cfg.mode?cfg.mode==='repeat_one':item.loop,muted:item.muted,
          controls:item.controls,autoplay:item.autoplay,playbackRate:item.playback_speed||1});
        video.style.opacity=item.opacity;video.style.filter='blur('+item.blur+'px)';
        overlay.style.background=item.overlay_color;overlay.style.opacity=item.overlay_opacity;
        one('#video-bg-container').hidden=false;
        if(one('.poster'))one('.poster').prepend(one('#video-bg-container'));
        if(item.autoplay)video.play().catch(()=>{});
        video.onended=()=>{
          if(!cfg.mode)return;
          if(cfg.mode==='random')play(Math.floor(Math.random()*items.length));
          else if(index+1<items.length)play(index+1);
          else if(cfg.mode==='repeat_all')play(0);
        };
      }
      play(cfg.mode==='random'?Math.floor(Math.random()*items.length):0);
    }).catch(()=>{});
  }
})();
