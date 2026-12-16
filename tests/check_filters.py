"""Check every model, width, configuration and decision combination against the data files."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright
import json
root=Path(__file__).resolve().parents[1]
points=[json.loads(p.read_bytes().decode('utf-8')) for p in (root/'data/points').glob('*.json')]
# Compare the UI with an independent grouping of the recommended data rows.
adoption={(p['id'],r['model'],r['w'],r['scene']) for p in points for r in p['rows'] if r.get('recommended')}
views={}
for p in points:
    views[p['id']]={(r['model'],r['w'],r['scene']) for r in p['rows']} | {('CPU 短测',w,'局部用例') for w in p['cpu_widths']} | {(m,w,p['aux_config']) for m,w in p.get('aux_scenes',[])}
with sync_playwright() as pw:
    b=pw.chromium.launch(channel=os.getenv('CATALOG_BROWSER','msedge' if os.name=='nt' else '') or None,headless=True)
    page=b.new_page(viewport={'width':1440,'height':950})
    page.goto((root/'index.html').as_uri())
    x=page.evaluate("""()=>{
            const out=[];
            for(const model of el('model').options)for(const width of el('width').options)for(const cfg of el('scene').options)for(const st of el('status').options){
                    const v=[model.value,width.value,cfg.value,st.value];
                    ['model','width','scene','status'].forEach((id,i)=>el(id).value=v[i]);
                    filter();
                    out.push([v,items.filter(it=>!it.hidden).map(it=>[it.id.slice(6),it.querySelector('.badge').textContent])])
            }
            reset();return out;
    }""")
    for (m,w,c,st),shown in x:
        exp={}
        for k,scopes in views.items():
            eligible=[(k,a,d,e) for a,d,e in scopes if (not m or a==m) and (not w or d==w) and (not c or e==c)]
            if not eligible:continue
            result='采用' if set(eligible)&adoption else '不采用'
            if not st or st==result:exp[k]=result
        assert dict(shown)==exp,((m,w,c,st),shown,exp)
    print('filter combinations OK',len(x))
    for w in (360,390,768,1024,1440):
        page.set_viewport_size({'width':w,'height':844})
        page.goto((root/'index.html').as_uri());page.wait_for_timeout(80)
        if w<=1000:page.locator('#direction').click()
        assert page.evaluate('innerWidth>=document.body.scrollWidth')
        print(w,page.evaluate("[scrollY,el('groupMenu').clientHeight,el('groupMenu').scrollHeight,rail.getBoundingClientRect().bottom,innerHeight]"))
        assert page.evaluate('rail.getBoundingClientRect().bottom <= innerHeight')
        page.locator('button[data-group="跨子系统组合 / 组合与消融"]').click()
        assert page.locator('tr.item:visible').count()>=3
        assert page.evaluate('scrollY')==0
        page.locator('#query').fill('p12r')
        page.locator('#point-p12r a').click()
        page.wait_for_timeout(70)
        assert page.evaluate('0 <= document.querySelector("#detail-p12r").getBoundingClientRect().top < innerHeight/2')
        page.locator('#detail-p12r .back').click()
        assert page.locator('#query').input_value()=='p12r'
    b.close()
