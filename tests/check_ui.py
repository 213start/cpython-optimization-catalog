"""Optional browser checks for the offline HTML. Requires Playwright with Edge or Chromium."""
from pathlib import Path
import csv
import io
import os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = (ROOT / 'index.html').as_uri()


def check_branches(page,width):
    def open_panel():
        if width<=1000 and not page.locator('#categoryDialog').is_visible():
            page.locator('#direction').click()

    def check_open(expected):
        actual=page.locator('.fold[aria-expanded="true"]').count()
        assert actual==expected and page.locator('.subgroups:not([hidden])').count()==expected, actual

    def choose(name):
        open_panel()
        page.locator('button[data-group="'+name+'"]').click()

    open_panel()
    groups=page.locator('.fold').count()
    check_open(groups)
    page.locator('#collapse').click()
    check_open(0)
    for i in (0,1):
        page.locator('.fold').nth(i).click()
    check_open(2)
    assert page.locator('.item:visible').count()==page.locator('.item').count()
    choose('多线程优化')
    check_open(2)
    assert page.locator('.group-heading:visible').count()==1
    choose('多线程优化 / 停放与唤醒')
    assert 'S20' in page.locator('.item:visible .ident').all_text_contents()
    check_open(2)
    open_panel()
    page.locator('#expand').click()
    check_open(groups)
    page.locator('#collapse').click()
    check_open(0)
    assert 'S20' in page.locator('.item:visible .ident').all_text_contents()
    choose('多线程优化')
    check_open(1)
    choose('通用优化')
    check_open(2)
    choose('')
    check_open(2)
    open_panel()
    page.locator('#expand').click()
    if width<=1000:
        page.keyboard.press('Escape')
    page.locator('#reset').click()
    check_open(groups)
    assert page.evaluate('scrollY')==0


def check_scopes(page):
    def visible():
        return set(page.locator('.item:visible .ident').all_text_contents())
    def select(model='',width='',scene='',status='采用'):
        for name,value in [('model',model),('width',width),('scene',scene),('status',status)]:
            page.locator('#'+name).select_option(value)
        return visible()

    page.locator('[data-focus="多线程优化"]').click()
    assert {'S01','S13','p05','sh91bias'} <= visible()
    assert not {'I02','p08','p12r'} & visible()
    page.locator('#comparable').check()
    assert {'S01','S02','S13','p05'} <= visible()
    assert 'sh91bias' not in visible()
    page.locator('#system').select_option('对象模型与容器')
    assert 'p05' in visible() and 'S01' not in visible()
    page.locator('[data-focus="通用优化"]').click()
    assert 'I02' in visible() and 'p05' not in visible()
    assert not select('HSTU',status='')
    page.locator('#reset').click()
    assert 'I02' in select('Facebook','W8','BS128 · 关 GIL')
    assert 'I02' not in select('RecSDK','W8','BS128 · 关 GIL')
    assert 'p12r' not in select('Facebook','W8')
    assert 'A' not in select('Facebook','W4')
    assert 'p11' not in select('Facebook','W4')
    assert 'p12r' in select('Facebook','W4','BS128 · 关 GIL')
    assert 'p12r' not in select('Facebook','W4','BS128 · 开 GIL')
    assert 'p11' in select('Facebook','W1','BS128 · 关 GIL')
    assert 'A' in select('RecSDK','W2','BS8 · 关 GIL')
    assert 'A' not in select('RecSDK','W2','BS128 · 关 GIL')
    assert not select('CPU 短测')
    assert 'p12r' in select('Facebook','W8',status='不采用')
    assert page.locator('#point-p12r .badge').inner_text()=='不采用'
    assert '0.93%' in page.locator('#point-p12r .matched').inner_text()
    page.locator('#reset').click()
    page.locator('#query').fill('RecSDK W8')
    assert 'p12r' not in visible()
    page.locator('#query').fill('BS128 W2 RecSDK')
    assert 'A' not in visible()
    page.locator('#query').fill('CALL_FUNCTION_EX')
    assert page.locator('#archive-match').is_visible()
    page.locator('#query').fill('LOAD_GLOBAL_MODULE')
    assert page.locator('#context-match').is_visible()
    page.locator('#query').fill('_CALL_METHOD_DESCRIPTOR_FAST_WITH_KEYWORDS')
    assert 'p06' in visible()
    page.locator('#reset').click()
    assert 'B' in select('CPU 短测','W1',status='')
    page.locator('#reset').click()


def check(page, width, height):
    problems = []
    page.on('pageerror', lambda error: problems.append(str(error)))
    page.on('request', lambda request: problems.append(request.url) if request.url.startswith('http') else None)
    page.set_default_timeout(4000)
    page.set_viewport_size({'width': width, 'height': height})
    page.goto(URL)
    page.wait_for_function("document.fonts.status==='loaded'")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    ids = page.locator('.item .ident').all_text_contents()
    assert len(ids) == len(set(ids)) > 0
    assert page.locator('.why').count()==page.locator('.why-coverage').count()==len(ids)
    assert page.locator('.individual').count()==len(ids)
    assert page.locator('tr.item .badge').count()==len(ids)
    assert page.locator('.group-heading').count()==int(page.locator('.stats dd').first.text_content())
    assert len(ids) == int(page.locator('.stats dd').nth(1).text_content())
    assert page.locator('.pairs').count() == int(page.locator('.stats dd').nth(2).text_content())
    assert page.locator('.pairs tbody tr').count() == int(page.locator('.stats dd').nth(3).text_content())
    check_branches(page,width)
    for k in ids:
        page.locator(f'#point-{k} .jump').click()
        page.wait_for_function("k=>location.hash==='#detail-'+k", arg=k)
        assert page.evaluate("""k=>{
          const t=document.getElementById('detail-'+k);
          return !!t.querySelector('.metric,.subtable tbody tr')
            && t.getBoundingClientRect().top >= document.querySelector('.mast').offsetHeight-1
            && t.getBoundingClientRect().top < innerHeight/2;
        }""",k), k
        page.locator(f'#detail-{k} .back').click()
        page.wait_for_function("k=>location.hash==='#point-'+k", arg=k)
        assert page.evaluate("""k=>{
          const t=document.getElementById('point-'+k).getBoundingClientRect();
          return t.top>=document.querySelector('.toolbar').getBoundingClientRect().bottom-1
            && t.top<innerHeight;
        }""",k),k
    page.locator('#query').fill('S13')
    assert page.locator('.item:visible .ident').all_text_contents() == ['S13']
    page.locator('#point-S13 a').click()
    page.locator('#detail-S13 .pairs summary').first.click()
    assert page.locator('#detail-S13 .pairs[open] .subtable').is_visible()
    page.locator('#detail-S13 .back').click()
    assert page.locator('#query').input_value()=='S13'
    page.locator('#reset').click()
    page.locator('#query').fill('PyMutex_LockTimed')
    assert {'S01','S02'}<=set(page.locator('.item:visible .ident').all_text_contents())
    page.locator('#query').fill('S10')
    assert page.locator('#context-match').is_visible()
    page.locator('#query').fill('p02b')
    assert page.locator('#archive-match').is_visible()
    page.locator('#query').fill('no-such-operation-12345')
    assert page.locator('#empty').is_visible()
    page.locator('#clear').click()
    check_scopes(page)
    page.locator('#model').select_option('CPU 短测')
    page.locator('#width').select_option('W1')
    assert 'p09s' in page.locator('.item:visible .ident').all_text_contents()
    page.locator('#reset').click()
    page.locator('#query').fill('p07')
    assert 'W1' in page.locator('#point-p07 .ranges').inner_text()
    assert 'HSTU' in page.locator('#point-p07 .ranges').inner_text()
    page.locator('#reset').click()
    with page.expect_download() as download:
        page.locator('#export').click()
    exported=list(csv.reader(io.StringIO(download.value.path().read_bytes().decode('utf-8-sig'))))
    assert [row[2] for row in exported[1:]]==ids
    assert all(row[6] in ('采用','不采用') and all(row[i] for i in (0,1,8,9,10,11,12)) for row in exported[1:])
    for fragment in ('detail-p12r','detail-S15','detail-p02b','controls','method'):
        page.goto(URL+'#'+fragment)
        assert page.locator('#'+fragment).is_visible()
    assert not problems, problems
    print(width, 'OK', len(ids), 'round trips, filters, raw pairs, download, deep links')


if __name__ == '__main__':
    with sync_playwright() as pw:
        channel = os.getenv('CATALOG_BROWSER', 'msedge' if os.name == 'nt' else '')
        browser = pw.chromium.launch(channel=channel or None, headless=True)
        print('Chromium', browser.version)
        for viewport in ((1440,950),(390,844)):
            page = browser.new_page(accept_downloads=True)
            check(page,*viewport)
            page.close()
        browser.close()
