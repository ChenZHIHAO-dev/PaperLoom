"""冻结正文的证据 ID 协议：完整覆盖原文，逐 claim 重建逐字引文。

词法数字/单位/条件检查不等同于语义蕴含核验；正式科学结论仍须人工审阅。
本模块不联网，不读私人笔记，不让模型生成或修补原文引文。
"""

import hashlib
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from .provider import ProviderError

PROTOCOL = 'source-ids-v1'
UNIT_VERSION = 'complete-offset-units-v1'
MAX_CITATIONS = 16
FIELDS = {'sections': ('problem', 'evidence', 'method', 'validation'),
          'conditions': ('models', 'hardware', 'workloads', 'metrics')}


class EvidenceError(ProviderError):
    def __init__(self, reason, *, group=None, field=None, claim_index=None, language=None):
        super().__init__('invalid_output_language' if reason == 'invalid_claim_language' else 'invalid_model_output')
        self.detail = {'reason': reason, 'group': group, 'field': field, 'claim_index': claim_index}
        if language:
            self.detail['language'] = language


def source_units(material, max_unit_chars=700):
    """所有字符（含空白）由无重叠[start,end)片段覆盖；版本参与ID，绝不跨版借证据。"""
    if type(max_unit_chars) is not int or max_unit_chars < 1:
        raise EvidenceError('invalid_source_unit')
    units, seen = [], set()
    for block in material.get('blocks', []):
        if not isinstance(block.get('id'), str) or block['id'] in seen or not isinstance(block.get('text'), str):
            raise EvidenceError('invalid_source_unit')
        seen.add(block['id'])
        text, start = block['text'], 0
        while start < len(text):
            end = min(len(text), start + max_unit_chars)
            if end < len(text):
                boundaries = list(re.finditer(r'(?<=[.!?。！？;；])\s+|\n+', text[start:end]))
                if boundaries and boundaries[-1].end() >= max_unit_chars // 2:
                    end = start + boundaries[-1].end()
            fragment = text[start:end]
            identity = [UNIT_VERSION, material.get('paper_version'), material.get('source_hash'),
                        block['id'], start, end, fragment]
            digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:16]
            unit = {'id': 's-' + digest, 'block_id': block['id'], 'start': start, 'end': end,
                    'text': fragment, 'label': block.get('label') or block['id']}
            for name in ('url', 'page'):
                if name in block:
                    unit[name] = block[name]
            units.append(unit)
            start = end
    return units


def prepare_parts(material, max_chars=None):
    """仅按已取得材料分组；内部保留冻结blocks，发模型时只发送一份source_units。"""
    if max_chars is not None and (type(max_chars) is not int or max_chars < 0):
        raise EvidenceError('invalid_source_unit')
    width = min(700, max_chars) if max_chars else 700
    units = source_units(material, width)
    if not units:
        raise EvidenceError('invalid_source_unit')
    groups, current, size = [], [], 0
    for unit in units:
        if max_chars and current and size + len(unit['text']) > max_chars:
            groups.append(current)
            current, size = [], 0
        current.append(unit)
        size += len(unit['text'])
    if current:
        groups.append(current)
    return [{**material, 'evidence_protocol': PROTOCOL, 'source_units': group,
             'blocks': [block for block in material['blocks'] if block['id'] in {unit['block_id'] for unit in group}]}
            for group in groups]


def request_material(part):
    """唯一一份完整正文文本；不同时携带blocks和source_units而重复计费。"""
    return {**{key: value for key, value in part.items() if key != 'blocks'},
            'evidence_protocol': PROTOCOL, 'output_languages': ['zh', 'en']}


def _units(part):
    # 不依赖重新分段宽度猜测：逐条校验冻结offset/text和包含版本的原始ID。
    blocks = {block['id']: block for block in part.get('blocks', [])}
    units = {}
    for unit in part.get('source_units', []):
        block = blocks.get(unit.get('block_id'))
        start, end = unit.get('start'), unit.get('end')
        if (not block or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(block['text'])
                or block['text'][start:end] != unit.get('text')):
            raise EvidenceError('invalid_source_unit')
        identity = [UNIT_VERSION, part.get('paper_version'), part.get('source_hash'), unit['block_id'], start, end, unit['text']]
        expected = 's-' + hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:16]
        if unit.get('id') != expected or expected in units:
            raise EvidenceError('invalid_source_unit')
        if any(unit.get(key) != block.get(key) for key in ('url', 'page')):
            raise EvidenceError('invalid_source_unit')
        units[expected] = unit
    if not units:
        raise EvidenceError('invalid_source_unit')
    return units


_WORDS = dict(zip(('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty').split(), range(21)))
_UNIT = {
    'milliseconds': ('s', '.001'), 'millisecond': ('s', '.001'), 'ms': ('s', '.001'), '毫秒': ('s', '.001'),
    'microseconds': ('s', '.000001'), 'us': ('s', '.000001'), 'μs': ('s', '.000001'), '微秒': ('s', '.000001'),
    'seconds': ('s', '1'), 'second': ('s', '1'), 's': ('s', '1'), '秒': ('s', '1'),
    'khz': ('hz', '1000'), 'hz': ('hz', '1'), '赫兹': ('hz', '1'),
    'millimeters': ('m', '.001'), 'mm': ('m', '.001'), '毫米': ('m', '.001'),
    'cm': ('m', '.01'), '厘米': ('m', '.01'), 'meters': ('m', '1'), 'metres': ('m', '1'), 'm': ('m', '1'), '米': ('m', '1'),
    'degrees': ('deg', '1'), 'degree': ('deg', '1'), '°': ('deg', '1'), '度': ('deg', '1'),
    '%': ('percent', '1'), 'percent': ('percent', '1'), '％': ('percent', '1'),
    'gpus': ('gpu', '1'), 'gpu': ('gpu', '1'), 'cpus': ('cpu', '1'), 'cpu': ('cpu', '1'),
    'times': ('count', '1'), 'time': ('count', '1'), '次': ('count', '1'),
    'runs': ('count', '1'), 'run': ('count', '1'), 'trials': ('count', '1'), 'trial': ('count', '1'),
    'repetitions': ('count', '1'), 'repetition': ('count', '1'),
    # 训练/迭代步与运行次数、样本数、物理秒数分开，不能凭相同数字借用依据。
    'training steps': ('step', '1'), 'training step': ('step', '1'),
    'training iterations': ('step', '1'), 'training iteration': ('step', '1'),
    'steps': ('step', '1'), 'step': ('step', '1'), 'iterations': ('step', '1'), 'iteration': ('step', '1'),
    '次训练步': ('step', '1'), '训练步': ('step', '1'), '次迭代步': ('step', '1'), '迭代步': ('step', '1'), '步': ('step', '1'),
    'x': ('factor', '1'), '×': ('factor', '1'), '倍': ('factor', '1'),
    'gb': ('gb', '1'), 'mb': ('mb', '1'), 'tb': ('tb', '1'), 'n': ('N', '1'), 'nm': ('Nm', '1'),
    'kg': ('kg', '1'), 'kilograms': ('kg', '1'), 'kilogram': ('kg', '1'), '千克': ('kg', '1'), '公斤': ('kg', '1'),
    'g': ('kg', '.001'), 'grams': ('kg', '.001'), 'gram': ('kg', '.001'), '克': ('kg', '.001'),
    'rad': ('rad', '1'), 'radians': ('rad', '1'), 'radian': ('rad', '1'), '弧度': ('rad', '1'),
    'w': ('w', '1'), 'kw': ('w', '1000'), '瓦': ('w', '1'), 'pa': ('pa', '1'), 'kpa': ('pa', '1000'),
    'degrees of freedom': ('dof', '1'), 'dof': ('dof', '1'), '自由度': ('dof', '1'), '维': ('dim', '1'), 'dimensional': ('dim', '1'),
}
_UNIT_PATTERN = re.compile('(?:' + '|'.join(re.escape(value) for value in sorted(_UNIT, key=len, reverse=True)) + r')(?![a-z])', re.I)
_NUMBER = re.compile(r'(?:(?P<op><=|>=|<|>|≈|~)\s*|(?<![A-Za-z\d.])\s*)(?P<num>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:e[+-]?\d+)?)', re.I)


def _normalize(text):
    # “二次规划”是 quadratic programming 技术名，不是执行两次的数量声明。
    text = text.replace('二次规划', 'QP')
    # Preserve the distinction before NFKC turns Unicode subscripts into digits.
    text = re.sub(r'(?<![A-Za-z\d_])([A-Za-zΑ-Ωα-ω]+)[₀-₉]+', r'\1_index', text)
    text = unicodedata.normalize('NFKC', text).replace('−', '-').replace('≤', '<=').replace('≥', '>=').replace('≈', '~').replace('≃', '~')
    # Explicit mathematical subscripts are locators, not measured values. Do not
    # consume sum bounds (i=1), interval endpoints or a subsequent initializer =0.
    text = re.sub(r'(?<![A-Za-z\d_])([A-Za-zΑ-Ωα-ω]+)_(?:\{\s*(?:\d+|[A-Za-zΑ-Ωα-ω](?:\s*[+-]\s*\d+)?)\s*\}|\d+(?![A-Za-z\d_.]))',
                  r'\1_index', text)
    text = re.sub(r'第(?:\d+|[〇零一二两三四五六七八九十百千万]+)个', '第某个', text)
    text = re.sub(r'(上|前|后|下|每)一个', r'\1某个', text)
    # Only explicit base-ten exponent syntax is a scientific-number literal.
    power = r'(?:\{\s*(?P<braced>[+-]?\d+)\s*\}|(?P<plain>[+-]?\d+))(?!\d|\.\d)'
    coefficient = re.compile(r'(?<![A-Za-z\d_.])(?P<coefficient>[+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:×|\\times|\\cdot|\*)\s*10\s*\^\s*' + power)
    text = coefficient.sub(lambda m: m['coefficient'] + 'e' + (m['braced'] or m['plain']), text)
    exponent = re.compile(r'(?<![A-Za-z\d_.])(?P<sign>[+-]?)10\s*\^\s*' + power)
    text = exponent.sub(lambda m: m['sign'] + '1e' + (m['braced'] or m['plain']), text)
    # 两侧明示数字的尺寸乘号只保留原数值，不当作加速倍数，也不推算乘积。
    # 科学记号已在前面处理，不能把 1×10^3 拆成尺寸。
    text = re.sub(r'(?<![A-Za-z\d_.])([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:×|\\times)\s*(?=[+-]?(?:\d|\.\d))',
                  r'\1 by ', text)
    # 明示训练单位内部允许提取 PDF 时产生的空白/换行，不改变原文。
    text = re.sub(r'\b(training)\s+(steps?|iterations?)\b', r'\1 \2', text, flags=re.I)
    text = re.sub(r'次\s*(训练|迭代)\s*步', r'次\1步', text)
    # Decimal tuple exponent shifts are exact, even beyond Decimal's default
    # arithmetic precision; a bare k, kg, kHz or algebraic 2k+T is not a suffix.
    def scaled(match, places):
        value = Decimal(match[1]).as_tuple()
        return format(Decimal((value.sign, value.digits, value.exponent + places)), 'f')
    number = r'(?<![A-Za-z\d_.])([+-]?(?:\d+(?:\.\d+)?|\.\d+))'
    text = re.sub(number + r'万', lambda m: scaled(m, 4), text)
    text = re.sub(number + r'[kK](?![A-Za-z\d_+*/^=\-])', lambda m: scaled(m, 3), text)
    # “提出了一种方法/采用一个模型”中的一对应英文a/an，不能当实验计数。
    # 显式的仅/只/恰好/总共/唯一等仍保留数值，避免隐藏真正数量差异。
    article = re.compile(r'(提出|设计|构建|采用|使用|给出|开发|建立|形成|实现|引入|作为|是)(了)?\s*一(种|个)')
    def indefinite(match):
        prefix = text[max(0, match.start() - 10):match.start()]
        if re.search(r'(仅|只|恰好|总共|合计|唯一|至少|至多|不超过|不少于)(?:能|可以|能够|会)?$', prefix):
            return match[0]
        return match[1] + (match[2] or '') + '某' + match[3]
    text = article.sub(indefinite, text)
    text = re.sub(r'\^\s*\{?\s*\\circ\s*\}?|\\(?:degree|circ)', '°', text)
    text = text.replace('\\leq', '<=').replace('\\geq', '>=').replace('\\%', '%').replace('$', '')
    text = re.sub(r'\bdegrees?[-–\s]+of[-–\s]+freedom\b', 'dof', text, flags=re.I)
    text = re.sub(r'(?<=\d)\s*[–—-]\s*(?=\d)', ' to ', text)
    text = re.sub(r'\b(?:a\s+)?quarter\s+million\b', '250000', text, flags=re.I)
    text = re.sub(r'\b(?:a\s+)?half\s+million\b', '500000', text, flags=re.I)
    text = re.sub(r'\b(' + '|'.join(_WORDS) + r')\b', lambda match: str(_WORDS[match[0].lower()]), text, flags=re.I)
    # In "compares methods over 19 runs", over means across, not a lower bound.
    # Retain the quantitative meaning in "requires over 2000 training steps".
    text = re.sub(r'(\bcompar(?:e[sd]?|ing)\b[^.!?;\n]{0,100})\s+over(?=\s*\d+(?:\.\d+)?\s+(?:runs|trials|repetitions|datasets|tasks|workloads)\b)',
                  r'\1 across', text, flags=re.I)
    digits = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
    def chinese(match):
        value = match[0]
        if '十' in value:
            left, right = value.split('十')
            return str((digits.get(left, 1) * 10) + digits.get(right, 0))
        return str(digits[value])
    text = re.sub(r'(?:[一二两三四五六七八九]?十[一二三四五六七八九]?|[零〇一二两三四五六七八九])(?=个|张|台|颗|块|种|条|次|组|项|只|根|指|维|自由度|秒|米|毫秒|毫米|赫兹)', chinese, text)
    for phrase, operator in [('小于等于', '<='), ('不超过', '<='), ('不大于', '<='), ('至多', '<='), ('最多', '<='), ('no more than', '<='), ('at most', '<='),
                             ('greater than or equal to', '>='), ('大于等于', '>='), ('不少于', '>='), ('不低于', '>='), ('至少', '>='), ('最少', '>='), ('at least', '>='), ('no less than', '>='),
                             ('less than', '<'), ('fewer than', '<'), ('below', '<'), ('under', '<'), ('小于', '<'), ('少于', '<'), ('不足', '<'), ('不到', '<'), ('低于', '<'),
                             ('greater than', '>'), ('more than', '>'), ('over', '>'), ('above', '>'), ('大于', '>'), ('超过', '>'), ('多于', '>'), ('高于', '>'), ('approximately', '~'), ('approx.', '~'),
                             ('roughly', '~'), ('about', '~'), ('around', '~'), ('near', '~'), ('approaches', '~'), ('接近', '~'), ('约需', '~'), ('大约为', '~'), ('近似为', '~'), ('约为', '~'),
                             ('大约', '~'), ('近似', '~'), ('约', '~')]:
        text = re.sub(re.escape(phrase) + r'\s*(?=[+-]?\d)', operator, text, flags=re.I)
    return text


def numerical_facts(text):
    text, facts = _normalize(text), []
    for match in _NUMBER.finditer(text):
        try:
            value = Decimal(match['num'].replace(',', ''))
        except InvalidOperation:
            continue
        adjacent = text[match.end():]
        tail = re.sub(r'^\s*(?:个|张|台|颗|块)\s*', '', adjacent)
        tail = re.sub(r'^\s*[-]?\s*', '', tail)
        unit_match = _UNIT_PATTERN.match(tail)
        unit, scale = _UNIT[unit_match[0].lower()] if unit_match else ('', '1')
        if re.match(r'S(?=\s*[+\-]\s*[A-Z])', adjacent):
            unit, scale = '', '1'  # The adjacent S in 2S+T is an algebraic variable.
        if unit_match and unit_match[0].lower() in {'time', 'times'}:
            before = text[max(0, match.start() - 40):match.start()]
            after = tail[unit_match.end():unit_match.end() + 40]
            if re.search(r'\b(?:faster|slower|speedup|larger|smaller|as many|as much)\b', after, re.I) or re.search(r'\b(?:speedup|improvement|ratio|increase)\s*(?:of)?\s*$', before, re.I):
                unit = 'factor'
        facts.append((value * Decimal(scale), unit, match['op'] or '='))
    return facts


_CONDITIONS = {
    'simulation': r'\bsimulat(?:ion|ions|ed|or)\b|仿真|模拟实验',
    'hardware': r'\bhardware\b|\bphysical (?:robot|experiment|implementation)|实机|硬件|真实机器人',
    'theory': r'\btheor(?:y|etical|em)\b|理论|定理',
}


def _check_facts(text, source, where, condition_source=None):
    source_facts = numerical_facts(source)
    headers = re.findall(r'[([]\s*([^()\[\]]{1,24})\s*[)\]]', _normalize(source))
    inherited = {(_UNIT[match[0].lower()]) for header in headers
                 if (match := _UNIT_PATTERN.fullmatch(header.strip()))}
    if len(inherited) == 1:
        dimension, scale = next(iter(inherited))
        source_facts += [(value * Decimal(scale), dimension, operator) for value, unit, operator in source_facts if not unit]
    for value, unit, operator in numerical_facts(text):
        values = [fact for fact in source_facts if fact[0] == value]
        if not values:
            raise EvidenceError('unsupported_number', **where)
        dimensions = [fact for fact in values if not unit or fact[1] == unit]
        if not dimensions:
            raise EvidenceError('unsupported_unit', **where)
        if not any(fact[2] == operator for fact in dimensions):
            raise EvidenceError('unsupported_comparison', **where)
    for pattern in _CONDITIONS.values():
        if re.search(pattern, text, flags=re.I) and not re.search(pattern, condition_source or source, flags=re.I):
            raise EvidenceError('unsupported_condition', **where)


def source_text(selected):
    """Reconstruct exact contiguous offsets; never split a decimal at a unit boundary."""
    pieces, previous = [], None
    for unit in selected:
        if previous:
            pieces.append('' if previous['block_id'] == unit['block_id'] and previous['end'] == unit['start'] else '\n[separate source unit]\n')
        pieces.append(unit['text'])
        previous = unit
    return ''.join(pieces)


def resolve_claims(content, part):
    """逐claim验证并由冻结原文重建兼容双语阅读；从不跨claim借用数字或引文。"""
    from .service import validate_language

    if not isinstance(content, dict) or set(content) != set(FIELDS):
        raise EvidenceError('invalid_claim_schema')
    units = _units(part)
    localized = {language: {'sections': {}, 'conditions': {}} for language in ('zh', 'en')}
    for group, fields in FIELDS.items():
        if not isinstance(content[group], dict) or set(content[group]) != set(fields):
            raise EvidenceError('invalid_claim_schema', group=group)
        for field in fields:
            where = {'group': group, 'field': field}
            item = content[group][field]
            if not isinstance(item, dict) or set(item) != {'status', 'claims'} or not isinstance(item.get('claims'), list):
                raise EvidenceError('invalid_claim_schema', **where)
            if item['status'] not in {'supported', 'not_reported'} or (item['status'] == 'supported') != bool(item['claims']) or len(item['claims']) > 64:
                raise EvidenceError('invalid_claim_schema', **where)
            fragments = {'zh': [], 'en': []}
            for index, claim in enumerate(item['claims']):
                location = {**where, 'claim_index': index}
                if (not isinstance(claim, dict) or set(claim) != {'text_zh', 'text_en', 'source_ids'}
                        or not isinstance(claim['source_ids'], list) or not 1 <= len(claim['source_ids']) <= MAX_CITATIONS
                        or any(not isinstance(value, str) for value in claim['source_ids'])
                        or len(set(claim['source_ids'])) != len(claim['source_ids'])):
                    raise EvidenceError('invalid_claim_schema', **location)
                if any(value not in units for value in claim['source_ids']):
                    raise EvidenceError('unknown_source_id', **location)
                selected_ids = set(claim['source_ids'])
                selected = [unit for unit in units.values() if unit['id'] in selected_ids]
                quotes = [{**{key: unit[key] for key in ('block_id', 'start', 'end')}, 'source_id': unit['id'],
                           'quote': unit['text'], **{key: unit[key] for key in ('url', 'page') if key in unit}} for unit in selected]
                source = source_text(selected)
                condition_source = source + '\n' + '\n'.join(unit.get('label', '') for unit in selected)
                for language in ('zh', 'en'):
                    text = claim['text_' + language]
                    if not isinstance(text, str) or not text.strip() or len(text) > 250000:
                        raise EvidenceError('invalid_claim_schema', **location, language=language)
                    try:
                        validate_language(text, language)
                    except ProviderError:
                        raise EvidenceError('invalid_claim_language', **location, language=language) from None
                    _check_facts(text, source, {**location, 'language': language}, condition_source)
                    fragments[language].append({'text': text, 'evidence': quotes, 'source_ids': [unit['id'] for unit in selected], 'claim_index': index})
                if set(numerical_facts(claim['text_zh'])) != set(numerical_facts(claim['text_en'])):
                    raise EvidenceError('bilingual_fact_mismatch', **location)
            for language in localized:
                quotes = {json.dumps(quote, sort_keys=True, ensure_ascii=False): quote
                          for fragment in fragments[language] for quote in fragment['evidence']}
                localized[language][group][field] = {'status': item['status'],
                    'text': '\n\n'.join(fragment['text'] for fragment in fragments[language]),
                    'evidence': list(quotes.values()), 'fragments': fragments[language]}
    return localized


def diagnose(content, part):
    """只读列出每条claim的首个失败原因，供一次显式定向修正；不含原文。"""
    if not isinstance(content, dict) or set(content) != set(FIELDS):
        return [EvidenceError('invalid_claim_schema').detail]
    failures = []
    for group, fields in FIELDS.items():
        if not isinstance(content[group], dict) or set(content[group]) != set(fields):
            failures.append(EvidenceError('invalid_claim_schema', group=group).detail)
            continue
        for field in fields:
            item = content[group][field]
            if not isinstance(item, dict) or set(item) != {'status', 'claims'} or not isinstance(item.get('claims'), list):
                failures.append(EvidenceError('invalid_claim_schema', group=group, field=field).detail)
                continue
            if item['status'] not in {'supported', 'not_reported'} or (item['status'] == 'supported') != bool(item['claims']) or len(item['claims']) > 64:
                failures.append(EvidenceError('invalid_claim_schema', group=group, field=field).detail)
                continue
            for index, claim in enumerate(item['claims']):
                isolated = {section: {name: {'status': 'not_reported', 'claims': []} for name in names} for section, names in FIELDS.items()}
                isolated[group][field] = {'status': 'supported', 'claims': [claim]}
                try:
                    resolve_claims(isolated, part)
                except EvidenceError as error:
                    failures.append({**error.detail, 'group': group, 'field': field, 'claim_index': index})
    return failures
