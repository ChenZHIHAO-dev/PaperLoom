"""冻结全部正文字符、来源版本和逐字引用定位；不判断生成内容的科学正误。"""

import hashlib
import json
import re

from .provider import ProviderError

PROTOCOL = 'source-ids-v1'
UNIT_VERSION = 'complete-offset-units-v1'


class EvidenceError(ProviderError):
    def __init__(self, reason):
        super().__init__('invalid_model_output')
        self.detail = {'reason': reason}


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
