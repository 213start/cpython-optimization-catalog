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
STATES = ('采用', '不采用', '已撤回')
state_class = dict(zip(STATES, ('keep', 'reject', 'retired')))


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


def validate(points, archive, tables, context, basis):
    seen, hashes, mechanisms, pair_ids, groups = set(), set(), set(), set(), set()
    all_ids = {p['id'] for p in points + archive}
    active = {p['id']:p for p in points}
    visiting, checked = set(), set()

    def check_members(k):
        if k in checked:
            return
        require(k not in visiting, f'{k} 组合存在循环')
        visiting.add(k)
        members = active[k].get('members', [])
        require(len(set(members)) == len(members) and set(members) <= active.keys(),
                f'{k} 组合成员重复、已撤回或不存在')
        for child in members:
            check_members(child)
        visiting.remove(k)
        checked.add(k)

    for ident in active:
        check_members(ident)
    for p in points + archive:
        k = p['id']
        require(ID.fullmatch(k) and k.lower() not in seen, f'编号冲突或不合法 {k}')
        seen.add(k.lower())
        for field in ('title', 'mechanism', 'source', 'decision', 'conclusion', 'area', 'group', 'subsystem'):
            require(p.get(field, '').strip(), f'{k} 缺少 {field}')
        require(p['decision'] in STATES, f'{k} 结论类别不合法')
        require(set(p.get('links', []) + p.get('members', [])) <= all_ids, f'{k} 存在未定义的关联')
        require(k not in p.get('links', []) + p.get('members', []), f'{k} 关联自身')
        if p in archive:
            require(p['decision'] == '已撤回' and not p.get('rows'), f'{k} 撤回记录不能参与统计')
            continue
        require(p['decision'] != '已撤回' and p.get('family'), f'{k} 请移至撤回区或补齐机制组')
        for field in ('reason','coverage_reason'):
            require(p.get(field, '').strip(), f'{k} 缺少 {field}')
        require(p.get('coverage_basis') in basis, f'{k} 缺少覆盖范围的证据索引')
        require('decision_scope' in p and (p['decision']!='采用' or p['decision_scope'].strip()), f'{k} 缺少采用范围')
        cpu = p.get('cpu_widths')
        require(isinstance(cpu,list) and all(isinstance(w,str) and re.fullmatch(r'W[1-9][0-9]*',w)
                for w in cpu) and len(set(cpu))==len(cpu), f'{k} CPU 档位应为不重复的正整数 W 编号')
        if p.get('aux_scenes'):
            require(p.get('aux_config') and p.get('scope') and all(isinstance(v,list) and len(v)==2 and all(
                isinstance(z,str) and z.strip() for z in v) for v in p['aux_scenes']),f'{k} 补充工况缺失')
        require(any(r.get('recommended') is True for r in p['rows'])==(p['decision']=='采用'),
                f'{k} 版本结论与具体推荐工况不一致')
        fp = re.sub(r'\s+', '', p['source'] + p['mechanism']).casefold()
        require(fp not in mechanisms, f'{k} 源码位置和机制重复')
        mechanisms.add(fp)
        patch_hash = p.get('identity', {}).get('sha256', '')
        require(p.get('identity',{}).get('patch') and isinstance(patch_hash,str) and
                re.fullmatch('[a-f0-9]{64}', patch_hash) and patch_hash not in hashes,
                    f'{k} 补丁哈希错误或重复，请按原编号追加工况')
        hashes.add(patch_hash)
        if p.get('primary_table'):
            require(any(q['key']==p['primary_table'] and k in q['ids'] for q in tables), f'{k} 主表不存在')
        if not p.get('rows'):
            require(p.get('scope') and p.get('primary_table'), f'{k} 缺少实测范围或指定补充表')
            table = next(q for q in tables if q['key']==p['primary_table'])
            selected = p.get('primary_rows', [])
            require(selected and len(selected)==len(set(selected)) and all(
                type(i) is int and 1<=i<=len(table['rows']) for i in selected),f'{k} 主表行号无效')
            for index in selected:
                cells = table['rows'][index-1]
                require(any(k in str(cell).split() for cell in cells) or table['ids']==[k],
                        f'{k} 引用了其他版本的行 {index}')
        for r in p['rows']:
            fields = ('model', 'w', 'scene', 'card', 'stage', 'control', 'unit', 'lat', 'ref')
            require(all(isinstance(r.get(f),str) and r[f].strip() for f in fields) and r['pairs'], f'{k} 缺少工况或实测值')
            require(type(r.get('recommended',False)) is bool, f'{k} 采用标记须为布尔值')
            tag = (k, *(r[f] for f in fields[:-1]))
            require(tag not in groups, f'重复分组 {tag}')
            groups.add(tag)
            for pair in r['pairs']:
                require(isinstance(pair.get('ref'),str) and pair['ref'].strip(),f'{k} 配对缺少运行标识')
                key = ' '.join(pair['ref'].casefold().split())
                require(key not in pair_ids, f'重复配对 {key}')
                pair_ids.add(key)
                require(pair['order'] in ('AB', 'BA') and positive(pair['a']) and positive(pair['b']),
                        f'{key} 顺序或数值错误')
                require((pair.get('la') is None and pair.get('lb') is None) or
                        (positive(pair.get('la')) and positive(pair.get('lb'))), f'{key} 时延不完整')
                for name in ('cpu','p95','p99'):
                    value=pair.get(name)
                    require(value is None or (valid_number(value) and value >= -100), f'{key} {name} 变化率异常')
                    if value is not None and name.upper()==r['lat']:
                        require(latency(pair) is not None and math.isclose(value,latency(pair),abs_tol=1e-6),
                                f'{key} 同一时延指标不一致')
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


def ordered_scenes(p):
    scenes = defaultdict(set)
    for r in p['rows']:
        scenes[r['model']].add(r['w'])
    for model, width in p.get('aux_scenes', []):
        scenes[model].add(width)
    return {name:sorted(widths, key=lambda w: int(w[1:]) if re.fullmatch('W[0-9]+',w) else 999)
            for name,widths in scenes.items()}


def coverage(p):
    scopes = [model+' '+'/'.join(widths) for model,widths in ordered_scenes(p).items()]
    if p.get('aux_scenes'):
        scopes = [p['scope']+' · '+item for item in scopes]
    if not scopes:
        scopes = ['无独立整模数据']
    if p['cpu_widths']:
        scopes.append('CPU 短测 '+'/'.join(p['cpu_widths']))
    return scopes


def classification(groups):
    menu = []
    for i, (area, points) in enumerate(groups.items(), 1):
        children = defaultdict(int)
        for p in points:
            children[p['group']] += 1
        a = esc(area)
        menu.append(f'''<div class="branch"><div class="branch-row">
<button type="button" class="fold" aria-expanded="true" aria-controls="sub-{i}" aria-label="{a}子方向">
<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 6l4 4 4-4"/></svg></button>
<button class="choose" data-group="{a}" aria-pressed="false"><span>{a}</span><small>{len(points)}</small></button>
</div><div id="sub-{i}" class="subgroups">''')
        for sub, n in children.items():
            child = a+' / '+esc(sub)
            menu.append(f'<button data-group="{child}" aria-pressed="false"><span>{esc(sub)}</span><small>{n}</small></button>')
        menu.append('</div></div>')
    return ''.join(menu)


def is_thread_run(row):
    """Match coverage only. Timings and stages are never pooled by this key."""
    return row['model'] != 'HSTU' and re.fullmatch(r'W[1-9][0-9]*', row['w'])


def width_comparisons(p):
    groups = defaultdict(list)
    for i, r in enumerate(p['rows']):
        if is_thread_run(r):
            series = r.get('series') or r['ref'].partition('#')[0]
            key = (r['model'], r['scene'], r['card'], r['control'], series)
            groups[key].append(i)
    matched = set()
    for indices in groups.values():
        widths = {p['rows'][i]['w'] for i in indices}
        if 'W1' in widths and len(widths) > 1:
            matched.update(indices)
    return matched


def evidence(p):
    if width_comparisons(p):
        return '有同组 W1 与多线程记录'
    if not p['rows']:
        return '仅补充实验'
    return '缺少同组 W1 与多线程记录'


def cases(p):
    """Keep conditions together so eligibility cannot be borrowed from a different run."""
    result = []
    matched = width_comparisons(p)
    for i, row in enumerate(p['rows']):
        stat = stats(row)
        summary = f"{row['stage']} · {row['control']} → {p['id']} {percent(stat['pct'])}（{stat['pos']}/{stat['n']}）"
        result.append([row['model'], row['w'], row['scene'], row.get('recommended', False), summary, i in matched])
    for model, w in p.get('aux_scenes', []):
        result.append([model, w, p['aux_config'], False, p['scope'], False])
    for w in p['cpu_widths']:
        result.append(['CPU 短测', w, '局部用例', False, '短测仅供诊断', False])
    return result


def overview(groups, areas):
    cards = []
    for area, points in groups.items():
        meta = areas[area]
        count = len({p['group'] for p in points})
        covered = sum(bool(width_comparisons(p)) for p in points)
        cards.append(f"""<button type="button" class="focus-card {esc(meta['theme'])}"
data-focus="{esc(area)}" aria-pressed="false" aria-controls="points">
<span class="focus-name">{esc(area)}<b>{len(points)} 项</b></span>
<span class="focus-desc">{esc(meta['description'])}</span>
<span class="focus-total">{count} 个方向<i></i>{covered} 项有同组 W1 与多线程记录</span></button>""")
    return ''.join(cards)


def category_reason(p, areas):
    return p.get('classification_note') or areas[p['area']]['groups'][p['group']]


def adoption(p):
    note = esc(p.get('decision_scope', ''))
    return badge(p)+(f'<span class="restriction">{note}</span>' if note else '')


def index_table(groups, areas):
    result = []
    for number, (area, entries) in enumerate(groups.items(), 1):
        meta = areas[area]
        result.append(f'<tbody data-section="{esc(area)}" class="{esc(meta["theme"])}"><tr class="group-heading"><th colspan="4">'
                      f'<span>{number:02}</span>{esc(area)}<small>{len(entries)} 项</small>'
                      f'<em>{esc(meta["description"])}</em></th></tr>')
        previous = None
        for p in entries:
            k = p['id']
            if previous != p['group']:
                previous = p['group']
                hint = meta['groups'][previous]
                result.append(f'<tr class="minor" data-sub="{esc(previous)}"><th colspan="4">{esc(previous)}'
                              f'<span>{esc(hint)}</span></th></tr>')
            terms = [k, area, p['group'],p['subsystem'],category_reason(p, areas),evidence(p),p['family'],p['title'],p['mechanism'],p['source'],
                     p['related'],p['conclusion'],p['decision_scope'],p['reason'],p['coverage_reason'],
                     *coverage(p),*p.get('aliases',[]),*p.get('links',[]),*p.get('notes',[]),*p['identity'].values()]
            scenes = cases(p)
            terms.extend(' '.join(str(r[q]) for q in ('model','scene','w','stage','control')) +
                         ' 卡'+str(r['card']) for r in p['rows'])
            label = '明细' if p['rows'] else ('消融' if p.get('members') else '短测')
            ranges = ''.join(f'<span>{esc(v)}</span>' for v in coverage(p))
            result.append(f'''<tr id="point-{k}" class="item" data-status="{p["decision"]}" data-sub="{esc(previous)}"
data-system="{esc(p["subsystem"])}" data-search="{esc(" ".join(terms))}" data-scenes="{esc(json.dumps(scenes,ensure_ascii=False))}">
<td><code class="ident">{k}</code><strong>{esc(p['title'])}</strong><p>{esc(p['mechanism'])}</p>
<span class="system">{esc(p['subsystem'])}</span><span class="origin">{esc(p['source'])}</span></td>
<td><div>{adoption(p)}</div><div class="matched" hidden></div><p class="effect">{esc(p['conclusion'])}</p><p class="why">{esc(p['reason'])}</p></td>
<td><div class="evidence">{esc(evidence(p))}</div><div class="ranges">{ranges}</div><p class="why-coverage">{esc(p['coverage_reason'])}</p></td>
<td><a class="jump" href="#detail-{k}" aria-label="{k} {esc(p['title'])} 详细数据">{label} <svg><use href="#arrow"/></svg></a></td></tr>''')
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
            if q.get(secondary) is not None and secondary.upper()!=r['lat']:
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
    decision = ' <span class="badge keep">限定采用</span>' if r.get('recommended') else ''
    return f'''<tr class="metric"><td><b>{esc(r["model"])} · {esc(r["w"])}</b>{decision}<small>{esc(r["scene"])} · 卡 {esc(r["card"])}</small></td>
<td>{esc(r['stage'])}<small>对照为{esc(r['control'])}</small></td>
<td>{rate(s['a'])} → {rate(s['b'])}<small>{esc(r['unit'])}</small></td>
<td>{gain(s['pct'])}<small>{s['pos']}/{s['n']} 对提速</small></td>
<td>{esc(percent(s['lo']))} 至 {esc(percent(s['hi']))}<small>AB {esc(percent(s['ab']))} / BA {esc(percent(s['ba']))}</small></td>
<td>{ms(s['la'])} → {ms(s['lb'])}<small>{esc(r['lat'])} {esc(percent(s['lpct']))}</small></td></tr>
<tr class="subrow"><td colspan="6">{pairs}<span>{esc(r.get('note', ''))}{cpu}　{extra}</span></td></tr>'''


def related(p):
    members = p.get('members', [])
    neighbors = [k for k in p['links'] if k not in members]
    def labels(title, keys):
        if not keys:
            return ''
        links = ' '.join(link('detail-'+v,v,'other') for v in keys)
        return f'<span class="relations">{title}　{links}</span>'
    return labels('组合成员',members)+labels('相关对照',neighbors)+esc(p['related'])


def details_table(points, tables, basis, areas):
    families = defaultdict(list)
    by_id = defaultdict(list)
    for p in points:
        families[p['area'],p['group'],p['family']].append(p)
    for q in tables:
        for k in q['ids']:
            by_id[k].append(q)
    html_out = []
    for j, ((_,_,family), entries) in enumerate(families.items(),1):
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
<div class="point-title"><code>{k}</code><strong>{esc(p['title'])}</strong>{adoption(p)}<a href="#point-{k}" class="back">↑ 返回目录</a></div>
<div class="placement"><b>{esc(p["area"])} / {esc(p["group"])}</b><span>{esc(p["subsystem"])}</span>{esc(category_reason(p, areas))}</div>
<div class="individual"><div><b>吞吐与采用依据</b><p>{esc(p["conclusion"])}</p><p>{esc(p["reason"])}</p></div>
<div><b>测试范围 · {esc(evidence(p))}</b><p>{" · ".join(esc(v) for v in coverage(p))}</p><p>{esc(p["coverage_reason"])}</p></div></div>
<div class="relation">{related(p)}</div>
<details class="identity"><summary>源码位置、版本与测试范围依据</summary><p>{esc(basis[p['coverage_basis']])}</p><p>{esc(p['source'])}</p><p>{esc(p['mechanism'])}</p><p class="source">{sha}</p></details></td></tr>''')
            if p['rows']:
                html_out.append('<tr class="column">'+''.join(f'<th scope="col">{h}</th>' for h in
                    ['模型与并发','阶段与对照','吞吐 · 对照 → 候选','配对增幅','范围及换序中位数','时延 · ms'])+'</tr>')
                html_out.extend(comparison(r,k,i) for i,r in enumerate(p['rows'],1))
            else:
                html_out.append(f'<tr><td colspan="6"><b>{esc(p["scope"])}</b>　下表独立统计，不计入主表配对。</td></tr>')
                focus = next(q for q in by_id[k] if q['key']==p['primary_table'])
                selected = [focus['rows'][i-1] for i in p['primary_rows']]
                html_out.append(f'<tr><td colspan="6">{grid(focus,selected)}<p class="inline-note">{esc(focus["note"])}</p></td></tr>')
            html_out.append(f'<tr class="notes"><td colspan="6">{notes}<div>{more}</div></td></tr></tbody>')
        html_out.append('</table></div></section>')
    return ''.join(html_out)


def grid(q, rows=None):
    table = ''.join(f'<th scope="col">{esc(t)}</th>' for t in q['headers'])
    body = ''.join('<tr>'+''.join(f'<td>{esc(c)}</td>' for c in r)+'</tr>' for r in (rows or q['rows']))
    return f'<div class="scr"><table class="subtable" aria-label="{esc(q["title"])}"><thead><tr>{table}</tr></thead><tbody>{body}</tbody></table></div>'


def aux(q, target):
    codes = ' '.join(link('detail-'+v,v,'other') for v in q.get('ids',[]))
    return f'''<article id="{target}" class="aux" data-aliases="{esc(' '.join(q.get('aliases',[])))}"><div><h3>{esc(q['title'])}</h3><span>{codes}</span></div>
<p>{esc(q.get('note',''))}</p>{grid(q)}</article>'''


def retired(p, tables):
    target = f'detail-{p["id"]}'
    return (f'<section id="{target}" class="archive"><h3>{badge(p)} {esc(p["id"])} · {esc(p["title"])}</h3>'
            f'<p class="origin">{esc(p["source"])}</p><p>{esc(p["mechanism"])} {esc(p["conclusion"])}</p><p>{related(p)}</p><p>{esc(p["coverage_reason"])}</p>'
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
    areas = meta['areas']
    order = [(area, group) for area, info in areas.items() for group in info['groups']]
    for p in points + archive:
        require((p['area'], p['group']) in order, f"{p['id']} 的优化目标或子方向未定义")
    points.sort(key=lambda p: (order.index((p['area'], p['group'])), p['rank'], p['id']))
    tables = [load(x) for x in sorted((DATA/'tables').glob('*.json'))]
    context = load(DATA/'context.json')
    validate(points, archive, tables, context, meta['basis'])
    archive_ids = {p['id'] for p in archive}
    active_tables = [q for q in tables if not archive_ids.intersection(q['ids'])]
    groups = defaultdict(list)
    for p in points:
        groups[p['area']].append(p)
    menu = classification(groups)
    scenarios = [case for p in points for case in cases(p)]
    approved = sum(p['decision']=='采用' for p in points)
    rows = [r for p in points for r in p['rows']]
    count = sum(len(r['pairs']) for r in rows)
    csv_file = io.StringIO(newline='')
    writer = csv.writer(csv_file, lineterminator='\n')
    writer.writerow(['优化目标','子方向','编号','优化点','机制','源码位置','采用建议','适用限制','实测幅度','采用或不采用的原因','实测工况','为什么只测这些工况','范围依据','关联方案','补丁 SHA-256',
                     '源码子系统','归类依据','线程对照覆盖'])
    for p in points:
        writer.writerow([p['area'],p['group'],p['id'],p['title'],p['mechanism'],p['source'],
                         p['decision'],p['decision_scope'],p['conclusion'],p['reason'],' · '.join(coverage(p)),
                         p['coverage_reason'],meta['basis'][p['coverage_basis']],p['related'],p['identity'].get('sha256',''),
                         p['subsystem'],category_reason(p, areas),evidence(p)])
    values = dict(title='CPython 优化实验台账',version=esc(meta['version']),updated=esc(meta['updated']),
                  base=esc(meta['baseline'][:10]), directions=len(groups), count=len(points),
                  comparisons=count, rowcount=len(rows), menu=menu, approved=approved, rejected=len(points)-approved,
                  models=options(sorted({r[0] for r in scenarios},key=lambda x:(x=='CPU 短测',x)), '全部测试'),
                  configs=options(sorted({r[2] for r in scenarios}), '全部配置'),
                  states=options([d for d in STATES if any(p['decision']==d for p in points)],'全部结论'),
                  widths=options(sorted({r[1] for r in scenarios},key=lambda w:int(w[1:]) if re.fullmatch('W[0-9]+',w) else 999),'全部并发'),
                  overview=overview(groups, areas), systems=options(sorted({p['subsystem'] for p in points}), '全部源码子系统'),
                  index=index_table(groups,areas),
                  metrics=details_table(points,tables,meta['basis'],areas),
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
