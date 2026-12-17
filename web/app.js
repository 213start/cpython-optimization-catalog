'use strict';
document.documentElement.classList.add('js');
const el = id => document.getElementById(id);
const items = Array.from(document.querySelectorAll('tr.item'));
const sections = Array.from(document.querySelectorAll('[data-section]'));
const buttons = Array.from(document.querySelectorAll('[data-group]'));
const selectors = ['direction','model','width','scene','status','system'].map(el);
const comparable=el('comparable');
const cards=Array.from(document.querySelectorAll('[data-focus]'));
const query=el('query');
const folds=Array.from(document.querySelectorAll('.fold'));
const norm=s=>s.trim().toLowerCase().replaceAll('，',' ').replaceAll(',',' ');
const tokens=()=>norm(query.value).split(/\s+/).filter(Boolean);
const catalog=items.map(element=>{
  const badge=element.querySelector('.badge'), restriction=element.querySelector('.restriction');
  const evidence=element.querySelector('.evidence');
  return {element, evidence, fullEvidence:evidence.textContent, text:norm(element.dataset.search), group:element.closest('tbody').dataset.section,
    sub:element.dataset.sub, system:element.dataset.system, scenes:JSON.parse(element.dataset.scenes),
    id:element.id.slice(6).toLowerCase(), status:element.dataset.status,
    badge, restriction, scope:restriction?.textContent, matched:element.querySelector('.matched')};
});
const goals=new Map(cards.flatMap(card=>{
  const name=card.dataset.focus;
  return [[name,name],[name.replace(/优化$/,''),name]];
}));
const archiveText=norm(el('archive').textContent);
const annotations=Array.from(document.querySelectorAll('#controls article')).map(a=>({
  id:a.id, name:a.querySelector('h3').textContent,
  text:norm(a.textContent+' '+a.dataset.aliases)
}));

// Visibility of subgroups is independent of the active filter.
function openBranch(toggle, open){
  toggle.setAttribute('aria-expanded',String(open));
  el(toggle.getAttribute('aria-controls')).hidden=!open;
}
for(const btn of folds)btn.addEventListener('click',()=>openBranch(btn,btn.getAttribute('aria-expanded')!=='true'));
el('expand').addEventListener('click',()=>folds.forEach(btn=>openBranch(btn,true)));
el('collapse').addEventListener('click',()=>folds.forEach(btn=>openBranch(btn,false)));
const panel=el('categoryDialog'),rail=el('rail'),sidebar=rail.parentNode;
function closePanel(){
  if(panel.open)panel.close();
  if(rail.parentNode!==sidebar)sidebar.prepend(rail);
}
el('direction').addEventListener('click',()=>{
  panel.append(rail);
  panel.showModal();
  const selected=rail.querySelector('[aria-pressed=true]');
  if(selected && selected.offsetWidth)selected.scrollIntoView({block:'nearest'});
});
el('dismiss').addEventListener('click',closePanel);
panel.addEventListener('cancel',e=>{e.preventDefault();closePanel()});
panel.addEventListener('click',e=>{if(e.target===panel || e.target.closest('a'))closePanel()});
window.matchMedia('(min-width:1001px)').addEventListener('change',closePanel);

const sceneTokens=new Set(catalog.flatMap(it=>it.scenes.flatMap(s=>s.slice(0,3).flatMap(v=>norm(v).split(/\s+/)))));
const condition=t=>sceneTokens.has(t) || /^w\d+$|^bs\d+$|^单rank$|^[开关]gil$|^gil[开关]$/.test(t);
function sceneMatches(t,model,w,scene) {
  const pieces=[norm(model),norm(w),norm(scene)];
  if(t==='gil开'||t==='gil关')t=t.slice(-1)+'gil';
  return pieces.some(value=>value===t || value.split(/\s+/).includes(t) || value.replaceAll(' ','').replaceAll('·','').includes(t) && !/^(w|bs)\d+$/.test(t));
}
function filter(reposition=false) {
  const [group,model,width,config,status,system]=selectors.map(node=>node.value);
  const terms=tokens(), groupCounts=new Map();
  const conditions=terms.filter(condition), words=terms.filter(t=>!condition(t));
  const exact=words.length===1 ? catalog.find(it=>it.id===words[0]) : null;
  const narrowed=!!(model || width || config || conditions.length || comparable.checked);
  let shown=0, approved=0;
  for(const it of catalog){
    const eligible=it.scenes.filter(([m,w,c,,,paired])=>(!comparable.checked||paired) &&
      (!model||m===model) && (!width||w===width) &&
      (!config||c===config) && conditions.every(t=>sceneMatches(t,m,w,c)));
    const positive=eligible.some(s=>s[3]);
    const verdict=positive?'采用':'不采用';
    const matches=eligible.length && (!system||it.system===system) && (!status||status===verdict) &&
      (exact ? exact===it : words.every(t=>goals.has(t)?it.group===goals.get(t):it.text.includes(t)));
    const sub=it.group+' / '+it.sub;
    if(matches)for(const key of ['',it.group,sub])groupCounts.set(key,(groupCounts.get(key)||0)+1);
    it.element.hidden=!matches || (!!group && it.group!==group && sub!==group);
    if(it.element.hidden)continue;
    shown++;approved+=Number(positive);
    it.badge.textContent=verdict;
    it.badge.className='badge '+(positive?'keep':'reject');
    if(it.restriction)it.restriction.textContent=it.status==='采用'&&!positive?'所选工况不在推荐范围':it.scope;
    it.evidence.textContent=!narrowed ? it.fullEvidence :
      eligible.some(s=>s[5]) ? '匹配记录含同组 W1 与多线程对照' : '匹配记录无同组 W1 与多线程对照';
    it.matched.hidden=!narrowed;
    it.matched.textContent='';
    if(narrowed){
      const first=eligible.find(s=>s[3]) || eligible[0];
      const [m,w,c,,summary]=first;
      const rest=eligible.length>1?'，另有 '+(eligible.length-1)+' 组匹配':'';
      it.matched.textContent=m+' '+w+' · '+c+' · '+summary+rest;
    }
  }
  for(const node of sections){
    const entries=Array.from(node.querySelectorAll('.item:not([hidden])'));
    node.hidden=!entries.length;
    node.querySelector('small').textContent=entries.length+' 项';
    for(const line of node.querySelectorAll('.minor'))line.hidden=!entries.some(r=>r.dataset.sub===line.dataset.sub);
  }
  for(const btn of buttons){
    const g=btn.dataset.group;
    btn.setAttribute('aria-pressed',String(g===group));
    btn.querySelector('small').textContent=groupCounts.get(g)||0;
    btn.classList.toggle('parent-active',!!g && group.startsWith(g+' / '));
  }
  for(const card of cards)card.setAttribute('aria-pressed',String(card.dataset.focus===group.split(' / ')[0]));
  el('direction').textContent=group.split(' / ').pop()||'全部目标';
  for(const node of selectors)node.classList.toggle('chosen',!!node.value);
  el('found').textContent='显示 '+shown+' / '+items.length+' 项　·　限定采用 '+approved+' 项';
  el('empty').hidden=shown>0;
  const related=annotations.filter(a=>!exact && terms.length &&
    (shown===0 || terms.some(t=>['s10','mp','多进程','per_stream_queue'].includes(t))) &&
    terms.every(t=>a.text.includes(t)));
  const box=el('context-match');
  box.hidden=!related.length;
  box.replaceChildren('外部对照或诊断　');
  for(const r of related) {
    const a=document.createElement('a');a.href='#'+r.id;a.textContent=r.name+' ↘';box.append(a);
  }
  el('archive-match').hidden=!!exact || !terms.length || !terms.every(t=>archiveText.includes(t));
  if(reposition && el('catalog').getBoundingClientRect().top<document.querySelector('.mast').offsetHeight-1)
    el('catalog').scrollIntoView({block:'start'});
}
function reset(reposition=true) {
  query.value='';
  for (const sel of selectors) sel.value='';
  comparable.checked=false;
  filter(reposition);
}
function dimensions(){
  document.documentElement.style.setProperty('--tools',document.querySelector('.toolbar').offsetHeight+'px');
}
for(const btn of buttons)btn.addEventListener('click',()=>{
  if(btn.classList.contains('choose'))openBranch(btn.previousElementSibling,true);
  el('direction').value=btn.dataset.group;
  closePanel();
  filter(true);
});
for(const card of cards)card.addEventListener('click',()=>{
  const area=card.dataset.focus;
  const direction=el('direction');
  direction.value=direction.value===area?'':area;
  const branch=buttons.find(btn=>btn.dataset.group===area);
  if(direction.value && branch)openBranch(branch.previousElementSibling,true);
  filter(true);
});
for(const sel of [...selectors,comparable])sel.addEventListener('change',()=>filter(true));
query.addEventListener('input',()=>filter(true));
for(const id of ['clear','reset'])el(id).addEventListener('click',()=>reset());
document.addEventListener('keydown',e=>{
  if(!panel.open && e.key==='/' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.matches('input,select,textarea')) {
    e.preventDefault();el('catalog').scrollIntoView();query.focus({preventScroll:true});query.select();
  }
});
function unhide(id){
  const row=el(id);
  if (row && row.classList.contains('item') && row.hidden)reset(false);
}
document.addEventListener('click',e=>{
  const a=e.target.closest('a[href^="#"]');if(a)unhide(a.hash.slice(1));
});
window.addEventListener('popstate',()=>unhide(location.hash.slice(1)));
el('export').addEventListener('click',()=>{
  const blob=new Blob(['\uFEFF',el('sheet').value.replace(/\r?\n/g,'\r\n')],{type:'text/csv;charset=utf-8'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='CPython-优化点目录.csv';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
});
const navs=Array.from(document.querySelectorAll('nav a'));
const floatTop=document.querySelector('.float-top');
function active(){
  if(!panel.open && window.innerWidth>1000){
    const top=Math.max(rail.getBoundingClientRect().top,document.querySelector('.mast').offsetHeight+16);
    const room=Math.max(215, Math.floor(window.innerHeight-top-10))+'px';
    if(rail.style.getPropertyValue('--rail-height')!==room)rail.style.setProperty('--rail-height',room);
  }
  const current=navs.filter(a=>el(a.hash.slice(1)).getBoundingClientRect().top<145).pop() || navs[0];
  navs.forEach(a=>a.classList.toggle('selected',a===current));
  floatTop.hidden=window.scrollY<650;
}
filter();dimensions();active();
window.addEventListener('scroll',active,{passive:true});
window.addEventListener('resize',()=>{dimensions();active()});
new ResizeObserver(dimensions).observe(document.querySelector('.toolbar'));
