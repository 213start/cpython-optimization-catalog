'use strict';
document.documentElement.classList.add('js');
const el = id => document.getElementById(id);
const items = Array.from(document.querySelectorAll('tr.item'));
const sections = Array.from(document.querySelectorAll('[data-section]'));
const buttons = Array.from(document.querySelectorAll('[data-group]'));
const selectors = ['direction','model','width','status'].map(el);
const query = el('query');
const norm = s => s.trim().toLowerCase().replaceAll('，',' ').replaceAll(',',' ');
const tokens = () => norm(query.value).split(/\s+/).filter(Boolean);
const catalog = items.map(element => ({
  element, text:norm(element.dataset.search), group:element.closest('tbody').dataset.section, sub:element.dataset.sub,
  state:element.dataset.status, scenes:JSON.parse(element.dataset.scenes),
  id:element.id.slice(6).toLowerCase()
}));
const archiveText=norm(el('archive').textContent);
const annotations=Array.from(document.querySelectorAll('#controls article')).map(a=>({
  id:a.id, name:a.querySelector('h3').textContent,
  text:norm(a.querySelector('h3').textContent+' '+a.querySelector('p').textContent+' '+
    (a.id==='control-0'?'多进程 multiprocessing MP':''))
}));
function filter(reposition=false) {
  const [group,model,width,status] = selectors.map(node => node.value);
  const terms=tokens(), groupCounts = new Map();
  const exact=catalog.find(it=>it.id===norm(query.value));
  let shown=0;
  for (const it of catalog) {
    const matches = (!status || it.state===status) && (exact ? exact===it : terms.every(t=>it.text.includes(t))) &&
      ((!model && !width) || it.scenes.some(s=>(!model || s[0]===model) && (!width || s[1]===width)));
    const sub=it.group+' / '+it.sub;
    if (matches) for(const key of ['',it.group,sub]) groupCounts.set(key,(groupCounts.get(key)||0)+1);
    it.element.hidden = !matches || (!!group && it.group!==group && sub!==group);
    if (!it.element.hidden) shown++;
  }
  for (const node of sections) {
    const entries=Array.from(node.querySelectorAll('.item:not([hidden])'));
    node.hidden=!entries.length;
    node.querySelector('small').textContent=entries.length+' 项';
    for(const line of node.querySelectorAll('.minor'))line.hidden=!entries.some(r=>r.dataset.sub===line.dataset.sub);
  }
  for (const btn of buttons) {
    const g=btn.dataset.group;
    btn.setAttribute('aria-pressed',String(g===group));
    btn.querySelector('small').textContent=groupCounts.get(g)||0;
    if(btn.nextElementSibling?.classList.contains('subgroups')){
      const open=g===group || group.startsWith(g+' / ');
      btn.nextElementSibling.hidden=!open;
      btn.classList.toggle('parent-active',open && g!==group);
    }
  }
  for (const node of selectors) node.classList.toggle('chosen',!!node.value);
  el('found').textContent='显示 '+shown+' / '+items.length+' 项　·　限定采用 '+catalog.filter(it=>!it.element.hidden && it.state==='采用').length+' 项';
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
  if (reposition && el('catalog').getBoundingClientRect().top<document.querySelector('.mast').offsetHeight-1)
    el('catalog').scrollIntoView({block:'start'});
}
function reset(reposition=true) {
  query.value='';
  for (const sel of selectors) sel.value='';
  filter(reposition);
}
function dimensions(){
  document.documentElement.style.setProperty('--tools',document.querySelector('.toolbar').offsetHeight+'px');
}
for(const btn of buttons)btn.addEventListener('click',()=>{el('direction').value=btn.dataset.group;filter(true)});
for(const sel of selectors)sel.addEventListener('change',()=>filter(true));
query.addEventListener('input',()=>filter(true));
for(const id of ['clear','reset'])el(id).addEventListener('click',()=>reset());
document.addEventListener('keydown',e=>{
  if(e.key==='/' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.matches('input,select,textarea')) {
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
  const current=navs.filter(a=>el(a.hash.slice(1)).getBoundingClientRect().top<145).pop() || navs[0];
  navs.forEach(a=>a.classList.toggle('selected',a===current));
  floatTop.hidden=window.scrollY<650;
}
filter();dimensions();active();
window.addEventListener('scroll',active,{passive:true});
window.addEventListener('resize',dimensions);
new ResizeObserver(dimensions).observe(document.querySelector('.toolbar'));
