# -*- coding: utf-8 -*-
'''数字回溯校验：草稿生成后，把每个填入的数值和文字回到源文件对应区域核对，确认确实出现过。

校验对象（只看程序自动填入的内容；用户用 set 手工指定的、问题回答里的固定值不在此列）：
  测试数据   报告 fills 里来源为 S2:Sheet1!B27:B34 的实测值：取回源单元格原始值，格式化（小数位、有效数字）、
             取范围（最小~最大）、最大/最小/平均/中位、取负号之后要能还原
  规范表行   规范表逐行复制的单元格文字，必须由对应源表行的单元格文字拼成
  章节摘抄   章节摘抄里带来源段落的文字，必须出现在源段落里
  表单字段   型号、依据文件必须出现在源文件的标题或文件名里
  草稿回读   计划里的实测值与草稿对应单元格逐个对照（计划里有加行时跳过）

不一致的登记为 unverified：kind=source、verify=True，沿用终稿既有的“未核”拦截
（回答里没有对应的 key，只能改正后重出草稿，或经用户明确同意再 --accept-unverified）。
'''
from __future__ import annotations

import re

from . import tablemap, testdata
from .common import contains_model_code, fmt_number, norm_text, numeric_text, short, to_number
from .read_other import col_index as col_idx, measurement_value

_NUM = r'[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?'
_REF_RE = re.compile(r'^([^!]+)!([A-Za-z]+)(\d+)(?::([A-Za-z]+)(\d+))?$')
_CELL_ID = re.compile(r'^T\d+\.R\d+\.C\d+$')


# ======================================================================= 通用工具
def sheet_values(md, ref):
    '''Sheet1!B27:B34 -> 区域内非空单元格的原始值；找不到工作表或写法不对返回 None。'''
    m = _REF_RE.match(ref.strip())
    if not m:
        return None
    name, c0, r0, c1, r1 = m.groups()
    sh = next((s for s in md.m.get('sheets', []) if s['name'] == name), None)
    if sh is None:
        return None
    ca, cb = col_idx(c0), col_idx(c1 or c0)
    ra, rb = int(r0) - 1, int(r1 or r0) - 1
    vals = []
    for r in range(ra, min(rb, len(sh['rows']) - 1) + 1):
        row = sh['rows'][r]
        for c in range(ca, cb + 1):
            v = measurement_value(sh, r, c)
            if v is not None and str(v).strip() != '':
                vals.append(v)
    return vals


def _merge_rules(plan):
    rules = dict(testdata.DEFAULT_RULES)
    rules.update({k: v for k, v in (plan.get('rules') or {}).items() if v is not None})
    return rules


def _bad(res, target, detail):
    res['items'].append({'kind': 'source', 'verify': True, 'key': 'verify:' + target, 'name': target,
                         'detail': '数字回溯校验未通过：' + detail})


def _dec(tok):
    m = re.match(r'^[+-]?\d*\.(\d+)', tok)
    return len(m.group(1)) if m else 0


def _fmt_raw(nums, n=6):
    return ','.join(fmt_number(x, 6, 3) for x in nums[:n]) + ('…' if len(nums) > n else '')


def _candidates(nums, negate=False):
    '''源数值能还原出的所有候选：原值、最小、最大、平均、中位（取负号时再加相反数）。'''
    c = list(nums)
    if nums:
        s = sorted(nums)
        k = len(s) // 2
        c += [s[0], s[-1], sum(nums) / len(nums), s[k] if len(s) % 2 else (s[k - 1] + s[k]) / 2]
    return (c + [-x for x in c]) if negate else c


def _numeric_tokens(text, sep):
    '''把“最小~最大”拆成数字串；不是数字（如状态文字）返回 None。'''
    t = numeric_text(text)
    parts = None
    for s in (sep, '~', '～', '至'):
        if s and s != '-' and s in t:
            ps = [x.strip() for x in t.split(s)]
            if len(ps) == 2 and all(ps):
                parts = ps
                break
    if parts is None:
        m = re.match(r'^(%s)\s*-\s*(%s)$' % (_NUM, _NUM), t)
        parts = [m.group(1), m.group(2)] if m else [t]
    return parts if all(re.fullmatch(_NUM, p) for p in parts) else None


def _matches(tok, cands, rules):
    '''tok 能由某个候选值按规则格式化还原：完全相同，或精度不低于规则小数位且误差不超过自身精度的一半。'''
    try:
        v = float(tok)
    except ValueError:
        return False
    dec = rules.get('decimals', 2)
    for c in cands:
        if fmt_number(c, dec, rules.get('min_sig', 3)) == tok.lstrip('+'):
            return True
        if _dec(tok) >= dec and abs(v - c) <= 0.5 * 10 ** (-_dec(tok)) + 1e-9:
            return True
    return False


def check_value(value, raws, rules, how=''):
    '''value：填入的文字；raws：源区域原始值。通过返回 None，否则返回不一致的原因。'''
    v = (value or '').strip()
    if not raws:
        return '源区域里没有数据'
    pass_t, fail_t = rules.get('pass_text', '合格'), rules.get('fail_text', '不合格')
    nums = [to_number(x) for x in raws if to_number(x) is not None]
    stats = [str(x).strip().upper() for x in raws if to_number(x) is None]
    if v in (pass_t, fail_t):
        if nums:
            return '源数据是数值，填入的却是“%s”' % v
        if v == pass_t and not all(s in testdata.PASS_WORDS for s in stats):
            return '源数据里有不是“通过”的结果（%s）' % ','.join(sorted(set(stats))[:4])
        if v == fail_t and not any(s in testdata.FAIL_WORDS for s in stats):
            return '源数据里没有“不通过”的结果'
        return None
    toks = _numeric_tokens(v, rules.get('range_sep', '~'))
    if toks is None:        # 文本结果（非通过/不通过的状态文字）
        parts = [p.strip().upper() for p in v.split('/') if p.strip()]
        return None if parts and all(p in stats for p in parts) else '源数据里找不到“%s”' % short(v, 20)
    cands = _candidates(nums, '取负' in how)
    for t in toks:
        if not _matches(t, cands, rules):
            return '“%s”在源数据（%s）里还原不出来（取范围、最大、最小、平均后都对不上）' % (t, _fmt_raw(nums))
    return None


# ======================================================================= 测试数据
def _converted_range(md, ref, raw, index, fill, facts, rules, unit_cache):
    sheet_name, _, start, _, end = ref.groups()
    key = (id(md), sheet_name)
    if key not in unit_cache:
        sheet = next(s for s in md.m["sheets"] if s["name"] == sheet_name)
        parsed = testdata.parse_sheet(sheet, rules)
        unit_cache[key] = {row: unit for block in parsed["blocks"]
                           for row, unit in zip(block["rows"], testdata.reading_units(block))}
    conv = fill["unit_conversion"]
    entries = [facts[fid] for fid in fill.get("fact_ids", []) if fid in facts]
    declared = {item["value"]["units"][fill["symbol"]] for item in entries if isinstance(item.get("value"), dict)
                and fill["symbol"] in (item["value"].get("units") or {})}
    fallback = next(iter(declared)) if len(declared) == 1 else None
    units = [unit_cache[key].get(r) or fallback for r in range(int(start) - 1, int(end or start))]
    target_units = {item["evidence"].get("unit") for item in entries
                    if item["type"] == "值类型与极性" and isinstance(item.get("evidence"), dict) and "unit" in item["evidence"]}
    if (conv["target"] not in target_units or index >= len(conv["sources"]) or units != conv["sources"][index]
            or len(raw) != len(units) or "pass_code" in fill):
        return None
    scales = [testdata.unit_exponent(u, conv["target"]) for u in units]
    return None if None in scales else [testdata.scaled_reading(v, n) for v, n in zip(raw, scales)]


def _testdata(plan, models, rules, res, target=None):
    grids, unit_cache = {}, {}
    facts = {r["id"]: r for r in plan["report"].get("facts", [])}
    for f in plan['report'].get('fills', []):
        m = re.match(r'^(S\d+):(.+!.+)$', f.get('source') or '')
        if not m:
            continue
        value, how, tgt = f.get('value', ''), f.get('how', ''), f.get('target', '')
        if value == '':
            continue        # 留空不是“填入”；留空由问题回答或“无数据”决定，已在报告里单列
        if f.get('source_kind') == 'spec':
            # Specification rows are copied cell by cell and read back as a block; the combined
            # row label is not one literal value in the workbook. The draft readback covers them.
            res['skipped'].append('%s：%s' % (tgt, how))
            continue
        md = models.get(m.group(1))
        if md is None or md.m['type'] != 'xlsx':
            _bad(res, tgt, '找不到登记的源工作簿 ' + m.group(1))
            continue
        if target and f.get('target_header') and 'target_sample' in f:
            tid, _, col = tgt.split('.')
            if tid not in grids:
                grids[tid] = target.table_grid(tid)[0]
            grid = grids[tid]
            r0, r1 = f['target_header']
            c = int(col[1:])
            path = [row[c] for row in grid[r0:r1 + 1] if c < len(row) and row[c]]
            if tablemap.role_of(path)[1] != f['target_sample']:
                _bad(res, tgt, '目标样品列与原模板表头不符')
                continue
        if '按回答填合格' in how or '按回答填写固定值' in how:
            res['skipped'].append('%s：%s' % (tgt, how))        # 用户回答决定的值，不是从源数据算出来的
            continue
        raws, miss = [], []
        for i, part in enumerate(m.group(2).split(';')):
            vals = sheet_values(md, part)
            if vals is None:
                miss.append(part)
            else:
                ref = _REF_RE.fullmatch(part.strip())
                if f.get("unit_conversion"):
                    vals = _converted_range(md, ref, vals, i, f, facts, rules, unit_cache)
                    if vals is None:
                        miss.append(part + '（单位换算依据不符）')
                        continue
                raws += vals
                if 'source_sample' in f:
                    name, col, row, end_col, _ = ref.groups()
                    header = sheet_values(md, '%s!%s%d' % (name, col, f['header_row']))
                    if col != (end_col or col) or not header or testdata._sample_id(header[0]) != f['source_sample']:
                        miss.append(part + '（来源样品编号不符）')
                if 'range_labels' in f:
                    name, _, row, _, _ = ref.groups()
                    label_row = f.get("label_rows", [])[i] if i < len(f.get("label_rows", [])) else int(row)
                    if not 0 < label_row <= int(row):
                        miss.append(part + '（来源标签行越界）')
                        continue
                    label = sheet_values(md, '%s!%s%s:%s%s' % (name, f['label_col'], label_row, f['label_col'], row))
                    if not label or len(label) != 1 or i >= len(f['range_labels']) or str(label[0]).strip() != f['range_labels'][i]:
                        miss.append(part + '（来源标签不符）')
        res['checked'] += 1
        if miss:
            why = '找不到源区域 %s' % '、'.join(miss)
        elif 'pass_code' in f:
            codes = [testdata.measurement_number(raw) for raw in raws]
            ok = codes and all(code in (0, 1) for code in codes) and f['pass_code'] in (0, 1)
            expected = rules['pass_text' if all(code == f['pass_code'] for code in codes) else 'fail_text']
            why = None if ok and expected == value else '状态码或记录结论与所选的状态定义不符'
        elif f.get('value_kind') == 'flags':
            words = [str(raw).strip().upper() for raw in raws]
            if words and all(word in testdata.PASS_WORDS for word in words):
                expected = rules['pass_text']
            elif any(word in testdata.FAIL_WORDS for word in words):
                expected = rules['fail_text']
            else:
                expected = None
            why = None if expected == value else '原文判定与填写的合格/不合格不符'
        elif f.get('value_kind') == 'limits':
            lo, hi = map(testdata.parse_limit, f['limits'])
            numbers = [testdata.measurement_number(raw) for raw in raws]
            if not numbers or any(n is None for n in numbers) or lo is None and hi is None:
                why = '判定缺少有效数值读数或限值'
            else:
                if f.get('sign') == 'negate':
                    numbers = [n.copy_negate() for n in numbers]
                ok = all((lo is None or n >= lo) and (hi is None or n <= hi) for n in numbers)
                why = None if rules['pass_text' if ok else 'fail_text'] == value else '按确认的极性与逐个读数判定不符'
        elif 'limits' in f and raws:
            lo, hi = map(testdata.parse_limit, f['limits'])
            if '取负号' in how or '取绝对值' in how:
                nums = [testdata.measurement_number(v) for v in raws]
                if any(n is None for n in nums):
                    _bad(res, tgt, '取负号的源区域混有非数值读数')
                    continue
                raws = [n.copy_abs() if '取绝对值' in how else n.copy_negate() for n in nums]
            fmt = dict(rules, **rules.get('symbol_formats', {}).get(f.get('symbol'), {}))
            expected, _, _, _ = testdata.aggregate(raws, fmt, mode=f.get('aggregation'), lo=lo, hi=hi)
            why = None if value == expected else '按采用的取值方式、精度与限值复算为“%s”' % expected
        else:
            why = check_value(value, raws, rules, how)
        if why:
            _bad(res, tgt, '%s 填入“%s”（来源 %s）：%s' % (tgt, short(value, 30), short(f.get('source', ''), 40), why))


# ======================================================================= 规范表行
# ======================================================================= 章节摘抄
# ======================================================================= 表单字段
# ======================================================================= 草稿回读
# ======================================================================= 入口
def verify_draft(job, plan, draft=None):
    '''返回 {'items': 未通过的登记项, 'checked': 核对项数, 'skipped': 由回答决定未核的项, 'notes': 说明}。'''
    res = {'items': [], 'checked': 0, 'skipped': [], 'notes': []}
    rules = _merge_rules(plan)
    models = job.source_models()
    _testdata(plan, models, rules, res, job.target_model())
    _spec_rows(plan, models, res)
    _sections(plan, models, res)
    _fields(plan, models, job.data.get('task', ''), res)
    _orphans(plan, res)
    if draft:
        _readback(plan, draft, res, job.target_model())
    return res


# ----------------------------------------------------------------------- 规范表行
def _src_row_texts(md, ref, cols=None):
    '''T3.R2 或 Sheet!A7:I7 -> 源表该行（或其中指定列）的单元格文字，合并单元格已填充；找不到返回 None。'''
    if md is None:
        return None
    m = re.match(r'^(T\d+)\.R(\d+)$', ref or '')
    if m:
        if m.group(1) not in md.by or md.by[m.group(1)].get('t') != 'tbl':
            return None
        grid = md.table_grid(m.group(1))[0]
        r = int(m.group(2))
        if r >= len(grid):
            return None
        row = grid[r] if cols is None else [grid[r][c] for c in cols if c < len(grid[r])]
        return [x for x in row if x and x.strip()]
    m = re.match(r'^(.+)!([A-Za-z]+)(\d+)(?::[A-Za-z]+(\d+))?$', ref or '')
    if m and md.m.get('type') == 'xlsx':
        from . import tablemap
        sheet = next((s for s in md.m.get('sheets', []) if s.get('name') == m.group(1)), None)
        if sheet is None:
            return None
        grid = tablemap._sheet_grid(sheet)
        r = int(m.group(3)) - 1
        if r < 0 or r >= len(grid):
            return None
        row = grid[r] if cols is None else [grid[r][c] for c in cols if c < len(grid[r])]
        return [str(x) for x in row if x not in (None, '') and str(x).strip()]
    return None


def _covered(value, texts):
    '''value 由这些单元格文字拼成（允许去掉表注上标字母）；较长的说明文字因去掉上标而缺字时，按原顺序出现也算。'''
    full = norm_text(value)
    if not full:
        return True
    v, pieces = full, set()
    for t in texts:
        n = norm_text(t)
        pieces.add(n)
        if len(n) > 1 and n[-1] in 'abcde':
            pieces.add(n[:-1])
    for p in sorted(pieces, key=len, reverse=True):
        if p and p in v:
            v = v.replace(p, '', 1)
    if v == '':
        return True
    if len(full) < 6:
        return False
    it = iter(norm_text(' '.join(texts)))
    return all(ch in it for ch in full)


def _spec_rows(plan, models, res):
    '''规范表逐行复制（以及“与规范不一致”按规范覆盖）的单元格：必须能在登记的源表行、源列里找到。'''
    src = {}
    for o in plan['ops']:
        if o['op'] == 'comment' and (o.get('group') or '').startswith(('spec:', 'drift:')) and o.get('links'):
            src[(o['anchor'].split('.')[0], o['group'])] = (o['links'][0].get('alias'), o['links'][0].get('ref'))
    for o in plan['ops']:
        g = o.get('group') or ''
        if o['op'] != 'set_cell' or not g.startswith(('spec:', 'drift:')):
            continue
        value = ''.join(r[0] for r in o.get('runs', []))
        if not value.strip():
            continue
        alias, ref = src.get((o['cell'].split('.')[0], g), (None, None))
        texts = _src_row_texts(models.get(alias), ref, o.get('from_cols'))
        res['checked'] += 1
        if texts is None:
            _bad(res, o['cell'], '%s 填入“%s”，但没有登记可回查的源表行（%s）' % (o['cell'], short(value, 20), ref or '无'))
        elif not _covered(value, texts):
            _bad(res, o['cell'], '%s 填入“%s”，源表 %s:%s 的对应单元格（%s）里没有' % (o['cell'], short(value, 20), alias, ref, short(' | '.join(texts), 30)))


# ----------------------------------------------------------------------- 章节摘抄
def _para_ok(md, bid, text):
    b = md.get(bid)
    if not b:
        return '找不到源段落 %s' % bid
    v = norm_text(text)
    if not v or v in norm_text(b.get('text') or '') or v in norm_text('%s %s' % (b.get('label') or '', b.get('text') or '')):
        return None
    return '摘抄的文字在源段落 %s 里找不到' % bid


def _sections(plan, models, res):
    for o in plan['ops']:
        if o['op'] != 'insert_section':
            continue
        where = '章节“%s”' % short(o.get('requirement') or o.get('anchor', ''), 20)
        for it in o.get('items', []):
            alias = (it.get('src') or {}).get('alias')
            md = models.get(alias)
            if md is None:
                continue        # 待补充占位：没有来源内容可核
            for g in it.get('group', []):
                tp, why = g.get('type'), None
                if tp == 'para' and g.get('src') and not g.get('placeholder'):
                    why = _para_ok(md, g['src'], ''.join(r[0] for r in g.get('runs', []) if not str(r[1]).startswith('@')))
                elif tp == 'table':
                    why = None if md.by.get(g.get('table')) else '找不到源表 %s' % g.get('table')
                elif tp == 'figure':
                    why = None if md.by.get(g.get('fig')) else '找不到源图 %s' % g.get('fig')
                elif tp == 'kvtable':
                    blob = norm_text(' '.join((md.get(x) or {}).get('text', '') for x in (g.get('src') or [])))
                    miss = [r[1] for r in g.get('rows', []) if norm_text(r[1]) not in blob or norm_text(r[2]) not in blob]
                    why = ('列表项在源段落里找不到：' + '、'.join(short(x, 12) for x in miss[:3])) if miss else None
                else:
                    continue
                res['checked'] += 1
                if why:
                    _bad(res, where, '%s（%s）：%s' % (where, alias, why))


# ----------------------------------------------------------------------- 表单字段
def _fields(plan, models, task, res):
    '''型号、依据文件：必须出现在源文件标题或文件名里；括号里的版本说明要在标题或任务描述里。'''
    docs = {key: m for key, m in models.items() if key != 'T' and m.m['type'] != 'xlsx'}
    for f in plan['report'].get('fills', []):
        if f.get('how') not in ('型号识别', '依据文件', '任务指定型号'):
            continue
        v = f.get('value', '')
        core = re.sub(r'[（(][^（）()]*[）)]\s*$', '', v)
        ver = re.search(r'[（(]([^（）()]*)[）)]\s*$', v)
        res['checked'] += 1
        why = None
        alias = f.get('source_alias')
        sources = [docs[alias]] if alias in docs else ([] if alias else docs.values())
        raw_labels = [m.m.get(k, '') for m in sources for k in ('title', 'name')]
        labels = [norm_text(text) for text in raw_labels]
        if f['how'] == '任务指定型号':
            if not contains_model_code(task, core):
                why = '任务描述中找不到该完整型号'
        elif f['how'] == '型号识别' and re.fullmatch(r'[A-Za-z0-9-]+', core):
            if not any(contains_model_code(text, core) for text in raw_labels):
                why = '所引来源中找不到该完整型号'
        elif not core or not any(norm_text(core) in label for label in labels):
            why = '“%s”在所引源文件标题和文件名里找不到' % short(core, 24)
        elif ver and not any(norm_text(ver.group(1)) in text for text in labels + [norm_text(task)]):
            why = '括号里的“%s”既不在源文件标题里，也不在任务描述里' % short(ver.group(1), 16)
        if why:
            _bad(res, f.get('target', ''), '%s 填入“%s”：%s' % (f.get('target', ''), short(v, 30), why))


# ----------------------------------------------------------------------- 无出处的写入
def _orphans(plan, res):
    '''每个自动写入的实测值格，审核报告里都必须有对应的来源登记；有写入没出处的不能放行。'''
    reg = {f.get('target'): f.get('value', '') for f in plan['report'].get('fills', [])}
    for o in plan['ops']:
        if o['op'] == 'set_cell' and (o.get('group') or '').startswith('data:'):
            text = ''.join(r[0] for r in o.get('runs', []))
            if reg.get(o['cell']) != text:
                _bad(res, o['cell'], '%s 写入“%s”，但没有对应的来源登记（审核报告里查不到出处）' % (o['cell'], short(text, 20)))


# ----------------------------------------------------------------------- 草稿回读
def _top_blocks(blocks):
    return [b for b in blocks if b.get('t') in ('p', 'tbl') and 'in' not in b]


def _signature(b):
    if b['t'] == 'tbl':
        first = sorted((c for c in b.get('cells', []) if c['r'] == 0), key=lambda c: c['c'])
        return ('tbl', norm_text(' '.join(c['text'] for c in first)))
    return ('p', norm_text(b.get('text') or ''))


def align_blocks(template_blocks, draft_blocks):
    """Map template block ids to draft block ids by content order. Inserted sections and rows shift the
    numbering of everything after them, so ids alone cannot be compared."""
    import difflib
    a, b = _top_blocks(template_blocks), _top_blocks(draft_blocks)
    matcher = difflib.SequenceMatcher(None, [_signature(x) for x in a], [_signature(x) for x in b], autojunk=False)
    mapping = {}
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal' or (tag == 'replace' and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                if a[i1 + k]['t'] == b[j1 + k]['t']:
                    mapping[a[i1 + k]['id']] = b[j1 + k]['id']
    return mapping, b


def _template_text(template, cid, shifts):
    """Original template text for a planned cell id; rows added by the plan have no original text."""
    block, _, rest = cid.partition('.')
    if block in shifts and rest.startswith('R'):
        row = int(rest[1:].split('.', 1)[0])
        after, count = shifts[block]
        if after < row <= after + count:
            return ''
        if row > after + count:
            cid = '%s.R%d.%s' % (block, row - count, rest.split('.', 1)[1])
    original = template.get(cid) if template is not None else None
    return None if original is None else original['text']


def _readback(plan, draft, res, template=None):
    '''草稿回读：计划写入的格子，草稿里真的是这个值（写入失败、被后面的操作覆盖都会暴露）。
    计划里有加行或插入章节时，先按内容把模板块与草稿块对齐，再按对齐后的编号回读；插入的摘录逐段回读。'''
    ops = plan['ops']
    shifts = {o['table']: (o['after_row'], o['count']) for o in ops if o['op'] == 'add_rows'}
    sections = [o for o in ops if o['op'] == 'insert_section']
    from .workflow import planned_text
    want = planned_text(ops)
    for item in plan.get('report', {}).get('held_measurements', []):
        original = _template_text(template, item['target'], shifts)
        if original is not None:
            want.setdefault(item['target'], original)
    # Unmapped measurements have no entry in held_measurements. Also verify that
    # these stayed blank or retained the exact text already in the template.
    for cid, original in plan.get('report', {}).get('measurement_targets', {}).items():
        want.setdefault(cid, original)
    if not want and not sections:
        return
    shifted = bool(shifts or sections)
    try:
        from .finalize import texts_by_id
        got = dict(texts_by_id(draft))
        mapping, top = {}, []
        if shifted:
            from .read_docx import DocxReader
            blocks = DocxReader(draft).read()['blocks']
            mapping, top = align_blocks(template.m.get('blocks', []) if template is not None else [], blocks)
    except Exception as e:      # 回读不了不等于没问题：登记并拦截，不静默跳过
        _bad(res, '草稿回读', '草稿没能回读核对（%s），写入是否成功没有验证' % short(str(e), 60))
        return
    checked = 0
    for cid, text in want.items():
        block, sep, rest = cid.partition('.')
        actual = mapping.get(block, block) + sep + rest if shifted else cid
        checked += 1
        if actual not in got and cid in got and got[cid].strip() == text.strip():
            continue
        if actual not in got:
            _bad(res, cid, '%s 的单元格在草稿中缺失' % cid)
        elif got[actual].strip() != text.strip():
            _bad(res, cid, '%s 计划写入“%s”，草稿里实际是“%s”' % (cid, short(text, 20), short(got[actual], 20)))
    # Excerpts inserted into target sections: each paragraph, subheading and table appears after its anchor, in order.
    position = {b['id']: i for i, b in enumerate(top)}
    texts = [norm_text(b.get('text') or '') if b['t'] == 'p' else '' for b in top]
    for o in sections:
        where = '章节“%s”' % short(o.get('requirement') or o.get('anchor', ''), 20)
        cursor = position.get(mapping.get(o.get('anchor'), o.get('anchor')), 0)
        for item in o.get('items', []):
            for g in item.get('group', []):
                if g.get('type') in ('para', 'subheading'):
                    kind = 'p'
                    expected = norm_text(g.get('text') or ''.join(r[0] for r in g.get('runs', []) if not str(r[1]).startswith('@')))
                elif g.get('type') in ('table', 'kvtable'):
                    kind, expected = 'tbl', ''
                else:
                    continue
                checked += 1
                found = next((i for i in range(cursor, len(top)) if top[i]['t'] == kind and (not expected or expected in texts[i])), None)
                if found is None:
                    _bad(res, where, '%s 的摘录内容在草稿中没有找到：%s' % (where, short(expected or '表格', 24)))
                else:
                    cursor = found + 1
    res['readback'] = checked
    if shifted:
        res['notes'].append('计划含加行/插入章节，已按内容对齐块编号后回读，并逐段回读插入的摘录')


# ----------------------------------------------------------------------- 低置信度引用：读全回执
def mark_full_read(job, ref):
    '''show --full 读全之后登记回执：写进 answers.json（键 fullread:<引用>，绑定当前文件指纹）。
    终稿拦截沿用“未读取”项对 answers 的检查；文件换版后回执随旧回答一起失效。
    回执只证明“读全过”，不是用户对来源的确认。'''
    import datetime
    answers = job.read('answers.json', {}) or {}
    answers['fullread:' + ref] = {'label': '已用 show --full 读全', 'effect': {'ok': True, 'receipt': True},
                                  'fp': job.fingerprint(), 'answered_at': datetime.datetime.now().isoformat(timespec='seconds')}
    job.write('answers.json', answers)


def full_read_pending(job, report):
    '''report['need_full_read'] 里还没有读全回执（或回执已因文件换版失效）的引用。'''
    if not report.get('need_full_read'):
        return []
    answers = job.read('answers.json', {}) or {}
    fp = job.fingerprint()
    return [x for x in (report.get('need_full_read') or []) if (answers.get('fullread:' + x.get('ref', '')) or {}).get('fp') != fp]


def full_read_items(pending):
    '''没读全的引用登记为“未读取”（沿用终稿对 unread 的拦截）。'''
    return [{'kind': 'unread', 'key': 'fullread:' + x['ref'], 'name': x['ref'],
             'detail': '%s 只按标题/近似命中（%s），还没用 show --full 读全核对' % (x['ref'], x.get('why', ''))} for x in pending]


def summary(res):
    s = '数字回溯校验：已核对 %d 项' % res['checked']
    s += ('，%d 项在源文件里还原不出来' % len(res['items'])) if res['items'] else '，都能在源文件里还原'
    if res['skipped']:
        s += '；另有 %d 项由用户回答决定，未做回溯' % len(res['skipped'])
    return s
