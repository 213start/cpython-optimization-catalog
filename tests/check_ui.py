"""Optional browser checks for the offline HTML. Requires Playwright with Edge or Chromium."""
from pathlib import Path
import csv
import io
import os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = (ROOT / 'index.html').as_uri()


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
    if width > 1000:
        page.locator('button[data-group="多线程与同步"]').click()
        assert page.locator('.group-heading:visible').count()==1
        assert page.locator('.subgroups:visible').count()==1
        page.locator('button[data-group="多线程与同步 / 停放与唤醒"]').click()
    else:
        page.locator('#direction').select_option('多线程与同步 / 停放与唤醒')
    assert 'S20' in page.locator('.item:visible .ident').all_text_contents()
    page.locator('#reset').click()
    page.locator('#model').select_option('Facebook')
    page.locator('#width').select_option('W8')
    page.locator('#status').select_option('采用')
    assert 'p12r' in page.locator('.item:visible .ident').all_text_contents()
    page.locator('#reset').click()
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
