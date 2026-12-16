"""Build the portable offline catalog. Python 3.10+, standard library only."""
import argparse
import csv
import html
import io
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._-]*')
STATES = ('限定使用', '保留观察', '仅组合', '不建议', '过程版本', '已撤回')
state_class = dict(zip(STATES, ('keep', 'watch', 'bundle', 'reject', 'draft', 'retired')))


def read(path):
    return path.read_bytes().decode('utf-8', errors='strict')


def load(path):
    def reject_duplicates(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError(f'{path} 字段重复 {k}')
            result[k] = v
        return result
    return json.loads(read(path), object_pairs_hook=reject_duplicates)


def require(condition, description):
    if not condition:
        raise ValueError(description)


def esc(x):
    return html.escape(str(x), quote=True)


def valid_number(x):
    return type(x) in (float, int) and math.isfinite(x)


def positive(x):
    return valid_number(x) and x > 0


def rate(x):
    if x is None:
        return '—'
    return f'{x:,.0f}' if abs(x) >= 1000 else f'{x:,.2f}'


def percent(x):
    if x is None:
        return '—'
    if x == 0:
        return '0.00%'
    if abs(x) < .001:
        return ('+' if x > 0 else '−') + f'{abs(x):.2g}%'
    return (f'{x:+.3f}%' if abs(x) < .1 else f'{x:+.2f}%').replace('-', '−')


def change(pair):
    return 100 * (pair['b'] / pair['a'] - 1)


def latency(pair):
    return 100 * (pair['lb'] / pair['la'] - 1) if pair.get('la') else None


def mid(values):
    series = [x for x in values if x is not None]
    return median(series) if series else None


def stats(row):
    rr = row['pairs']
    gains = [change(p) for p in rr]
    return dict(a=mid(q['a'] for q in rr), b=mid(q['b'] for q in rr),
                pct=median(gains), lo=min(gains), hi=max(gains),
                pos=sum(g > 0 for g in gains), n=len(rr),
                la=mid(q.get('la') for q in rr), lb=mid(q.get('lb') for q in rr),
                lpct=mid(latency(q) for q in rr), cpu=mid(q.get('cpu') for q in rr),
                ab=mid(change(q) for q in rr if q['order'] == 'AB'),
                ba=mid(change(q) for q in rr if q['order'] == 'BA'))


def validate(points, archive, tables, context):
    seen, hashes, mechanisms, pair_ids, groups = set(), set(), set(), set(), set()
    all_ids = {p['id'] for p in points + archive}
    for p in points + archive:
        k = p['id']
        require(ID.fullmatch(k) and k.lower() not in seen, f'编号冲突或不合法 {k}')
        seen.add(k.lower())
        for field in ('title', 'mechanism', 'source', 'decision', 'conclusion', 'group'):
            require(p.get(field, '').strip(), f'{k} 缺少 {field}')
        require(p['decision'] in STATES, f'{k} 结论类别不合法')
        require(set(p.get('links', []) + p.get('members', [])) <= all_ids, f'{k} 存在未定义的关联')
        require(k not in p.get('links', []) + p.get('members', []), f'{k} 关联自身')
        if p in archive:
            require(p['decision'] == '已撤回' and not p.get('rows'), f'{k} 撤回记录不能参与统计')
            continue
        require(p['decision'] != '已撤回' and p.get('family'), f'{k} 请移至撤回区或补齐机制组')
        fp = re.sub(r'\s+', '', p['source'] + p['mechanism']).casefold()
        require(fp not in mechanisms, f'{k} 源码位置和机制重复')
        mechanisms.add(fp)
        patch_hash = p.get('identity', {}).get('sha256', '')
        if patch_hash:
            require(re.fullmatch('[a-f0-9]{64}', patch_hash) and patch_hash not in hashes,
                    f'{k} 补丁哈希错误或重复，请按原编号追加工况')
            hashes.add(patch_hash)
        if p.get('primary_table'):
            require(any(q['key']==p['primary_table'] and k in q['ids'] for q in tables), f'{k} 主表不存在')
        require(p.get('rows') or (p.get('scope') and any(k in q['ids'] for q in tables)),
                f'{k} 缺少模型配对，或缺少实测范围和补充表')
        for r in p['rows']:
            fields = ('model', 'w', 'scene', 'card', 'stage', 'control', 'unit', 'lat', 'ref')
            require(all(str(r.get(f, '')).strip() for f in fields) and r['pairs'], f'{k} 缺少工况或实测值')
            tag = (k, *(r[f] for f in fields[:-1]))
            require(tag not in groups, f'重复分组 {tag}')
            groups.add(tag)
            for pair in r['pairs']:
                key = (k, str(r['card']), pair['ref'])
                require(pair['ref'] and key not in pair_ids, f'重复配对 {key}')
                pair_ids.add(key)
                require(pair['order'] in ('AB', 'BA') and positive(pair['a']) and positive(pair['b']),
                        f'{key} 顺序或数值错误')
                require((pair.get('la') is None and pair.get('lb') is None) or
                        (positive(pair.get('la')) and positive(pair.get('lb'))), f'{key} 时延不完整')
                require(pair.get('cpu') is None or valid_number(pair['cpu']), f'{key} CPU 非数值')
            require(len({x.get('la') is None for x in r['pairs']}) == 1, f'{tag} 时延覆盖不一致')
    table_keys = set()
    for q in tables + context:
        require(q['title'] and q['headers'] and q['rows'] and
                all(len(row) == len(q['headers']) for row in q['rows']), f'表格缺列 {q["title"]}')
        if q in tables:
            require(q['ids'] and set(q['ids']) <= all_ids, f'无效表关联 {q["title"]}')
            require(ID.fullmatch(q['key']) and q['key'] not in table_keys, f'无效表键 {q["key"]}')
            table_keys.add(q['key'])


def link(target, label, cls=''):
    return f'<a class="{cls}" href="#{esc(target)}">{esc(label)}</a>'


def badge(p):
    d = p['decision']
    return f'<span class="badge {state_class[d]}">{esc(d)}</span>'


def options(values, first):
    return f'<option value="">{esc(first)}</option>' + ''.join(
        f'<option value="{esc(v)}">{esc(v)}</option>' for v in values)


def menu(groups):
    return ''.join(f'<button data-group="{esc(g)}" aria-pressed="false"><span>{esc(g)}</span>'
                   f'<small>{len(versions)}</small></button>' for g, versions in groups.items())


def index_table(groups):
    result = []
    for number, (group, entries) in enumerate(groups.items(), 1):
        result.append(f'<tbody data-section="{esc(group)}"><tr class="group-heading"><th colspan="4">'
                      f'<span>{number:02}</span>{esc(group)}<small>{len(entries)} 项</small></th></tr>')
        for p in entries:
            k = p['id']
            terms = [k, p['group'], p['family'], p['title'], p['mechanism'], p['source'],
                     p['related'], p['conclusion'], *p.get('aliases', []),
                     *p.get('links', []), *p.get('notes', []), *p['identity'].values()]
            scenes = {(r['model'], r['w']) for r in p['rows']}
            terms.extend(' '.join(str(r[q]) for q in ('model', 'scene', 'w', 'stage', 'control')) +
                         ' 卡' + str(r['card']) for r in p['rows'])
            if p.get('scope'):
                terms.append(p['scope'])
                if p['scope'] == '仅三方对照':
                    scenes.update({('Facebook','W1'), ('Facebook','W4')})
            detail = f'detail-{k}'
            label = '明细' if p['rows'] else ('消融' if p.get('members') else '短测')
            extra = f'<small class="scope">{esc(p["scope"])}</small>' if p.get('scope') else ''
            result.append(f'''<tr id="point-{k}" class="item" data-status="{p["decision"]}"
data-search="{esc(" ".join(terms))}" data-scenes="{esc(json.dumps(sorted(scenes),ensure_ascii=False))}">
<td><code class="ident">{k}</code></td>
<td><strong>{esc(p["title"])}</strong>{extra}<p>{esc(p["mechanism"])}</p>
<span class="origin">{esc(p["source"])}</span></td>
<td>{badge(p)}<p>{esc(p["conclusion"])}</p></td>
<td><a class="jump" href="#{detail}" aria-label="{k} {esc(p['title'])} 详细数据">{label} <svg><use href="#arrow"/></svg></a></td></tr>''')
        result.append('</tbody>')
    return ''.join(result)


def gain(x):
    name = 'up' if x > 0 else 'down' if x < 0 else ''
    return f'<b class="{name}">{esc(percent(x))}</b>'


def reference(q):
    return link('tab-' + q['key'], q['title'] + ' ↘', 'reference')


def comparison(r, k, i):
    s = stats(r)
    ms = lambda value: '—' if value is None else f'{value:,.3f}'
    data = []
    for j, q in enumerate(r['pairs'], 1):
        text = esc(q['ref']) + (' · ' + esc(q['note']) if q.get('note') else '')
        for secondary in ('p95','p99'):
            if secondary in q and secondary.upper()!=r['lat']:
                text += ' · '+secondary.upper()+' '+esc(percent(q[secondary]))
        data.append(f'''<tr><td>{j:02} · {esc(q["order"])}</td><td>{q["a"]:,.3f}</td>
<td>{q["b"]:,.3f}</td><td>{gain(change(q))}</td>
<td>{ms(q.get("la"))} → {ms(q.get("lb"))}</td><td>{esc(percent(latency(q)))}</td>
<td>{esc(percent(q.get("cpu")))}</td><td class="pair-id">{text}</td></tr>''')
    pairs = f'''<details class="pairs"><summary aria-label="{k} 第 {i} 组，共 {s['n']} 对原始记录">逐对数据 ({s['n']})</summary>
<div class="pair-body"><p>AB 对照先跑，BA 候选先跑。顺序不改变对照与候选列。CPU 列为每批工作线程用时变化。</p>
<div class="scr"><table class="subtable"><thead><tr><th>序号 · 顺序</th><th>对照吞吐</th><th>候选吞吐</th>
<th>吞吐变化</th><th>{esc(r['lat'])} 对照 → 候选 ms</th><th>时延变化</th><th>CPU</th><th>运行记录与备注</th></tr></thead>
<tbody>{''.join(data)}</tbody></table></div><p class="source">数据源　{esc(r['ref'])}</p></div></details>'''
    cpu = f'　CPU {esc(percent(s["cpu"]))}' if s['cpu'] is not None else ''
    measured = sum(q.get("cpu") is not None for q in r['pairs'])
    if 0 < measured < s['n']:
        cpu += f'（覆盖 {measured}/{s["n"]} 对）'
    extra = ''
    for name in ('p95','p99'):
        if name.upper() != r['lat'] and all(q.get(name) is not None for q in r['pairs']):
            extra += name.upper()+' '+esc(percent(median(q[name] for q in r['pairs'])))
    return f'''<tr class="metric"><td><b>{esc(r["model"])} · {esc(r["w"])}</b><small>{esc(r["scene"])} · 卡 {esc(r["card"])}</small></td>
<td>{esc(r['stage'])}<small>对照为{esc(r['control'])}</small></td>
<td>{rate(s['a'])} → {rate(s['b'])}<small>{esc(r['unit'])}</small></td>
<td>{gain(s['pct'])}<small>{s['pos']}/{s['n']} 对提速</small></td>
<td>{esc(percent(s['lo']))} 至 {esc(percent(s['hi']))}<small>AB {esc(percent(s['ab']))} / BA {esc(percent(s['ba']))}</small></td>
<td>{ms(s['la'])} → {ms(s['lb'])}<small>{esc(r['lat'])} {esc(percent(s['lpct']))}</small></td></tr>
<tr class="subrow"><td colspan="6">{pairs}<span>{esc(r.get('note', ''))}{cpu}　{extra}</span></td></tr>'''


def related(p):
    links = ' '.join(link('detail-'+v, v, 'other') for v in p['links'])
    return (f'<span class="relations">{links}</span>' if links else '') + esc(p['related'])


def details_table(points, tables):
    families = defaultdict(list)
    by_id = defaultdict(list)
    for p in points:
        families[p['group'],p['family']].append(p)
    for q in tables:
        for k in q['ids']:
            by_id[k].append(q)
    html_out = []
    for j, ((g,family), entries) in enumerate(families.items(),1):
        tabs = ''.join(link('detail-'+p['id'], p['id'], 'pill') for p in entries)
        html_out.append(f'<section class="family"><header><h3><span>{j:02}</span>{esc(family)}</h3>'
                        f'<div>{tabs}</div></header><div class="scr wide"><table class="metrics" aria-label="{esc(family)}">')
        for p in entries:
            k = p['id']
            info = p['identity']
            notes = ''.join(f'<p>{esc(n)}</p>' for n in p.get('notes',[]))
            more = ' '.join(reference(q) for q in by_id[k])
            sha = ' · '.join(esc(v) for v in (info.get('patch'),info.get('sha256'),info.get('commit')) if v)
            html_out.append(f'''<tbody id="detail-{k}" class="record"><tr class="title"><td colspan="6">
<div class="point-title"><code>{k}</code><strong>{esc(p['title'])}</strong>{badge(p)}<a href="#point-{k}" class="back">↑ 返回目录</a></div>
<p class="relation">{related(p)}</p>
<details class="identity"><summary>源码位置和版本</summary><p>{esc(p['source'])}</p><p>{esc(p['mechanism'])}</p><p class="source">{sha}</p></details></td></tr>''')
            if p['rows']:
                html_out.append('<tr class="column">'+''.join(f'<th scope="col">{h}</th>' for h in
                    ['模型与并发','阶段与对照','吞吐 · 对照 → 候选','配对增幅','范围及换序中位数','时延 · ms'])+'</tr>')
                html_out.extend(comparison(r,k,i) for i,r in enumerate(p['rows'],1))
            else:
                html_out.append(f'<tr><td colspan="6"><b>{esc(p["scope"])}</b>　{esc(p["conclusion"])}</td></tr>')
                focus = next((q for q in by_id[k] if q['key']==p.get('primary_table')), by_id[k][0])
                selected = [r for r in focus['rows'] if k in r[:1] or any(k in str(v).split() for v in r)]
                html_out.append(f'<tr><td colspan="6">{grid(focus, selected or focus["rows"])}</td></tr>')
            html_out.append(f'<tr class="notes"><td colspan="6">{notes}<div>{more}</div></td></tr></tbody>')
        html_out.append('</table></div></section>')
    return ''.join(html_out)


def grid(q, rows=None):
    table = ''.join(f'<th scope="col">{esc(t)}</th>' for t in q['headers'])
    body = ''.join('<tr>'+''.join(f'<td>{esc(c)}</td>' for c in r)+'</tr>' for r in (rows or q['rows']))
    return f'<div class="scr"><table class="subtable" aria-label="{esc(q["title"])}"><thead><tr>{table}</tr></thead><tbody>{body}</tbody></table></div>'


def aux(q, target):
    codes = ' '.join(link('detail-'+v,v,'other') for v in q.get('ids',[]))
    return f'''<article id="{target}" class="aux"><div><h3>{esc(q['title'])}</h3><span>{codes}</span></div>
<p>{esc(q.get('note',''))}</p>{grid(q)}</article>'''


def retired(p, tables):
    target = f'detail-{p["id"]}'
    return (f'<section id="{target}" class="archive"><h3>{badge(p)} {esc(p["id"])} · {esc(p["title"])}</h3>'
            f'<p>{esc(p["mechanism"])} {esc(p["conclusion"])}</p><p>{related(p)}</p>'
            + ''.join(f'<p>{esc(text)}</p>' for text in p['notes'])
            + ''.join(aux(q,'tab-'+q['key']) for q in tables if p['id'] in q['ids'])+'</section>')


def render():
    meta = load(DATA/'catalog.json')
    archive = meta['withdrawn']
    points = []
    for file in (DATA/'points').glob('*.json'):
        p = load(file)
        require(file.stem == p['id'], f'文件名与编号不符 {file}')
        points.append(p)
    points.sort(key=lambda p:(p['rank'],p['id']))
    tables = [load(x) for x in sorted((DATA/'tables').glob('*.json'))]
    context = load(DATA/'context.json')
    validate(points, archive, tables, context)
    archive_ids = {p['id'] for p in archive}
    active_tables = [q for q in tables if not archive_ids.intersection(q['ids'])]
    groups = defaultdict(list)
    for p in points:
        groups[p['group']].append(p)
    rows = [r for p in points for r in p['rows']]
    count = sum(len(r['pairs']) for r in rows)
    csv_file = io.StringIO(newline='')
    writer = csv.writer(csv_file, lineterminator='\n')
    writer.writerow(['方向','编号','优化点','机制','源码位置','结论标签','优化幅度与结论','关联方案','数据范围','补丁 SHA-256'])
    for p in points:
        writer.writerow([p['group'],p['id'],p['title'],p['mechanism'],p['source'],p['decision'],
                         p['conclusion'],p['related'],p.get('scope','整模配对'),p['identity'].get('sha256','')])
    values = dict(title='CPython 优化实验台账',version=esc(meta['version']),updated=esc(meta['updated']),
                  base=esc(meta['baseline'][:10]), directions=len(groups), count=len(points),
                  comparisons=count, rowcount=len(rows), menu=menu(groups),
                  models=options(sorted({r['model'] for r in rows}), '全部模型'),
                  states=options([d for d in STATES if any(p['decision']==d for p in points)],'全部结论'),
                  widths=options(sorted({r['w'] for r in rows},key=lambda w:int(w[1:]) if re.fullmatch('W[0-9]+',w) else 999),'全部并发'),
                  groups=options(groups,'全部方向'), index=index_table(groups),
                  metrics=details_table(points,tables),
                  appendix=''.join(aux(q,'tab-'+q['key']) for q in active_tables),
                  navtables=''.join(link('tab-'+q['key'],q['title']) for q in active_tables),
                  context=''.join(aux(q,f'control-{i}') for i,q in enumerate(context)),
                  withdrawn=''.join(retired(p,tables) for p in archive),
                  csv=esc(csv_file.getvalue()),style=read(ROOT/'web/style.css'),script=read(ROOT/'web/app.js'))
    template = read(ROOT/'web/shell.html')
    document = re.sub(r'\{\{(\w+)\}\}',lambda m:str(values[m[1]]),template)
    ids = re.findall(r'(?<=\s)id="([^"]+)"',document)
    anchors = set(re.findall(r'href="#([^"]+)"',document))
    require(len(ids)==len(set(ids)) and anchors<=set(ids), f'重复锚点或链接失效 {anchors-set(ids)}')
    require('\ufffd' not in document and not re.search(r'\{\{\w+\}\}',document), '内容异常')
    print(f'{len(groups)} directions, {len(points)} versions, {len(rows)} groups, {count} pairs, {len(tables)} supplemental tables')
    return document


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='Verify data and check that index.html is current')
    args = parser.parse_args()
    doc = render()
    dest = ROOT/'index.html'
    if not args.check:
        if dest.exists():
            read(dest)
        tmp = dest.with_suffix('.html.tmp')
        with tmp.open('xb') as f:
            f.write(doc.encode('utf-8'))
        require(read(tmp)==doc, '临时文件校验失败')
        tmp.replace(dest)
    require(read(dest)==doc, 'index.html 与数据不一致，请运行 python build.py')
    print('index.html OK')
