"""0模型调用的显式原文校对发布。模型原始响应、费用记录和论文原文保持不变。

只处理已有公开证据ID任务；默认草稿/预览严格只读。显式变更必须明列到既有
claim，发布前仍通过同一来源、语言、数值和单位验证。校对结果不冒充纯自动合格。
"""

import hashlib
import json
import uuid
from copy import deepcopy

from fastapi import HTTPException

from ..db import connect
from ..settings import get_settings
from . import automatic, evidence, materials, service
from .provider import ProviderError, parse_content


class ReviewError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _hash(value):
    return hashlib.sha256(_encoded(value).encode()).hexdigest()


def _table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _text(value, maximum):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= maximum
            and not any(ord(char) < 32 and char not in '\r\n\t' for char in value))


def _location(content, value):
    group, field, index = value.get('group'), value.get('field'), value.get('claim_index')
    if (not isinstance(group, str) or group not in evidence.FIELDS or not isinstance(field, str)
            or field not in evidence.FIELDS[group] or type(index) is not int):
        raise ReviewError('invalid_review_target')
    claims = content[group][field]['claims']
    if not 0 <= index < len(claims):
        raise ReviewError('invalid_review_target')
    return group, field, index


def _shape(content):
    """草稿允许待修的来源ID/数值，但完整结构不能由审核入口猜测补齐。"""
    if not isinstance(content, dict) or set(content) != set(evidence.FIELDS):
        raise ReviewError('invalid_review_draft')
    for group, fields in evidence.FIELDS.items():
        if not isinstance(content[group], dict) or set(content[group]) != set(fields):
            raise ReviewError('invalid_review_draft')
        for field in fields:
            item = content[group][field]
            if (not isinstance(item, dict) or set(item) != {'status', 'claims'} or item['status'] not in {'supported', 'not_reported'}
                    or not isinstance(item['claims'], list) or len(item['claims']) > 64
                    or (item['status'] == 'supported') != bool(item['claims'])):
                raise ReviewError('invalid_review_draft')
            for claim in item['claims']:
                if (not isinstance(claim, dict) or set(claim) != {'text_zh', 'text_en', 'source_ids'}
                        or not isinstance(claim['text_zh'], str) or len(claim['text_zh']) > 250000
                        or not isinstance(claim['text_en'], str) or len(claim['text_en']) > 250000
                        or not isinstance(claim['source_ids'], list) or len(claim['source_ids']) > 8
                        or any(not isinstance(value, str) or len(value) > 128 for value in claim['source_ids'])):
                    raise ReviewError('invalid_review_draft')


def _response(row):
    if not row['response']:
        raise ReviewError('review_response_unavailable')
    try:
        data = json.loads(row['response'])
        raw = data.get('raw_response') or {}
        if raw.get('finish_reason') not in (None, 'stop'):
            raise ReviewError('review_response_incomplete')
        content = data.get('content')
        if not isinstance(content, dict) and isinstance(raw.get('content'), str):
            content = parse_content(raw['content'])
        if not isinstance(content, dict):
            raise ReviewError('review_response_unavailable')
        return content, data.get('usage') or raw.get('usage') or {}
    except (ValueError, TypeError, AttributeError, ProviderError):
        raise ReviewError('review_response_unavailable') from None


def _coverage(frozen):
    evidence._units(frozen)
    for block in frozen['blocks']:
        cursor = 0
        for unit in sorted((value for value in frozen['source_units'] if value['block_id'] == block['id']), key=lambda value: value['start']):
            if unit['start'] != cursor:
                raise ReviewError('incomplete_review_material')
            cursor = unit['end']
        if cursor != len(block['text']):
            raise ReviewError('incomplete_review_material')


def _load(db, settings, paper_id, job_id):
    paper = automatic.raw_paper(db, paper_id)
    if not _table(db, 'paper_analysis_jobs'):
        raise ReviewError('public_review_job_required')
    job = db.execute('SELECT * FROM paper_analysis_jobs WHERE id=? AND paper_id=?', (job_id, paper['id'])).fetchone()
    if not job or job['language'] != 'zh' or job['status'] not in {'failed', 'interrupted', 'completed'}:
        raise ReviewError('public_review_job_required')
    base = json.loads(job['material'])
    policy = json.loads(job['policy'])
    if policy.get('evidence_protocol') != evidence.PROTOCOL:
        raise ReviewError('public_source_id_review_required')
    metadata = base.get('metadata') or {}
    scope = base.get('scope')
    complete = ((scope == 'full_text' and metadata.get('coverage') == 'full_text' and metadata.get('format') in {'html', 'pdf'})
                or (scope == 'abstract' and metadata.get('coverage') == 'abstract' and metadata.get('format') == 'abstract'))
    if not complete or base.get('abstract_is_excerpt') or not base.get('blocks'):
        raise ReviewError('complete_review_material_required')
    parts = db.execute('SELECT * FROM paper_analysis_parts WHERE job_id=? ORDER BY part_index', (job_id,)).fetchall()
    if len(parts) != 1:
        raise ReviewError('single_part_review_required')
    part = parts[0]
    frozen = json.loads(part['material'])
    if frozen.get('evidence_protocol') != evidence.PROTOCOL or frozen.get('blocks') != base.get('blocks'):
        raise ReviewError('incomplete_review_material')
    _coverage(frozen)
    if automatic.material_identity(frozen) != automatic.material_identity(base):
        raise ReviewError('review_material_changed')
    try:
        current = materials.select(settings, paper)
    except HTTPException:
        raise ReviewError('review_material_changed') from None
    if automatic.material_identity(current) != automatic.material_identity(base):
        raise ReviewError('review_material_changed')
    # HTTP前已证明未发送的审计保留原样，但它不是实际0/1模型响应链的一环。
    attempts = db.execute("SELECT * FROM paper_analysis_attempts WHERE job_id=? AND status<>'not_sent' ORDER BY attempt_index", (job_id,)).fetchall()
    if not attempts or attempts[0]['attempt_index'] != 0 or len(attempts) > 2:
        raise ReviewError('review_response_unavailable')
    if any(row['part_index'] != part['part_index'] or row['attempt_index'] != index for index, row in enumerate(attempts)):
        raise ReviewError('invalid_review_attempts')
    content, first_usage = _response(attempts[0])
    _shape(content)
    content = deepcopy(content)
    usages = [first_usage]
    for attempt in attempts:
        request = json.loads(attempt['request'])
        if ('source_units' in request and request['source_units'] != frozen['source_units']) or request.get('evidence_protocol', evidence.PROTOCOL) != evidence.PROTOCOL:
            raise ReviewError('review_material_changed')
    if len(attempts) == 2:
        targets = json.loads(attempts[1]['request']).get('repair_targets')
        patched, usage = _response(attempts[1])
        usages.append(usage)
        if not isinstance(targets, list) or not targets or len(targets) > 512:
            raise ReviewError('invalid_repair_targets')
        expected = set()
        for value in targets:
            if not isinstance(value, dict):
                raise ReviewError('invalid_repair_targets')
            identity = _location(content, value)
            if identity in expected:
                raise ReviewError('invalid_repair_targets')
            if 'claim' in value and value['claim'] != content[identity[0]][identity[1]]['claims'][identity[2]]:
                raise ReviewError('invalid_repair_targets')
            expected.add(identity)
        repairs = patched.get('repairs') if set(patched) == {'repairs'} else None
        if not isinstance(repairs, list) or len(repairs) != len(expected):
            raise ReviewError('incomplete_review_repairs')
        seen = set()
        for value in repairs:
            if not isinstance(value, dict) or set(value) != {'group', 'field', 'claim_index', 'claim'}:
                raise ReviewError('incomplete_review_repairs')
            identity = _location(content, value)
            if identity not in expected or identity in seen:
                raise ReviewError('incomplete_review_repairs')
            seen.add(identity)
            content[identity[0]][identity[1]]['claims'][identity[2]] = deepcopy(value['claim'])
        _shape(content)
    digest = _hash({'job_id': job_id, 'paper_id': paper['id'], 'material': base, 'part_material': frozen,
                    'attempts': [{key: row[key] for key in ('attempt_index', 'request', 'response')} for row in attempts]})
    return {'job': job, 'part': part, 'frozen': frozen, 'content': content, 'digest': digest, 'usages': usages,
            'paper_id': paper['id'], 'paper_version': base.get('paper_version'), 'source_hash': base.get('source_hash'),
            'material_metadata': metadata}


def draft(settings, paper_id, job_id):
    """只读重建完整模型草稿；不把模型原响应判为自动合格，不发送任何请求。"""
    with connect(settings.database_path) as db:
        loaded = _load(db, settings, paper_id, job_id)
    data = json.loads(loaded['job']['data'])
    return {key: loaded[key] for key in ('paper_id', 'content', 'digest', 'paper_version', 'source_hash', 'material_metadata')} | {
        'job_id': job_id, 'review_status': data.get('review_status'), 'review_id': data.get('review_id'),
        'diagnostics': evidence.diagnose(loaded['content'], loaded['frozen']), 'model_calls': 0}


def _patch(loaded, document):
    if not isinstance(document, dict) or set(document) != {'expected_digest', 'paper_version', 'source_hash', 'changes', 'summary'}:
        raise ReviewError('invalid_review_document')
    if document['expected_digest'] != loaded['digest']:
        raise ReviewError('review_digest_changed')
    if document['paper_version'] != loaded['paper_version'] or document['source_hash'] != loaded['source_hash']:
        raise ReviewError('review_material_changed')
    changes = document['changes']
    if not _text(document['summary'], 4000) or not isinstance(changes, list) or not 1 <= len(changes) <= 128:
        raise ReviewError('invalid_review_document')
    content, seen = deepcopy(loaded['content']), set()
    for change in changes:
        required, editable = {'group', 'field', 'claim_index', 'note'}, {'source_ids', 'text_zh', 'text_en'}
        if (not isinstance(change, dict) or not required <= set(change) or set(change) - required - editable
                or not set(change) & editable or not _text(change['note'], 2000)):
            raise ReviewError('invalid_review_change')
        identity = _location(content, change)
        if identity in seen:
            raise ReviewError('duplicate_review_target')
        seen.add(identity)
        claim = content[identity[0]][identity[1]]['claims'][identity[2]]
        for name in editable & set(change):
            value = change[name]
            if name == 'source_ids':
                if (not isinstance(value, list) or not 1 <= len(value) <= 8 or any(not isinstance(item, str) or len(item) > 128 for item in value)
                        or len(set(value)) != len(value)):
                    raise ReviewError('invalid_review_change')
            elif not _text(value, 250000):
                raise ReviewError('invalid_review_change')
            claim[name] = deepcopy(value)
    if content == loaded['content']:
        raise ReviewError('review_has_no_changes')
    return content


def publish(settings, paper_id, job_id, review_document, apply=False):
    """预览和发布用相同严格校验。写入仅限公开job/part和新增原文校对审计。"""
    with connect(settings.database_path) as db:
        if apply:
            db.execute('BEGIN IMMEDIATE')
        loaded = _load(db, settings, paper_id, job_id)
        corrected = _patch(loaded, review_document)
        localized = evidence.resolve_claims(corrected, loaded['frozen'])
        document_hash = _hash(review_document)
        old = db.execute('SELECT * FROM paper_analysis_reviews WHERE job_id=? ORDER BY created_at DESC', (job_id,)).fetchone() if _table(db, 'paper_analysis_reviews') else None
        if old and old['document_hash'] != document_hash:
            raise ReviewError('review_already_published')
        report = {'mode': 'review_publish' if apply else 'review_preview', 'paper_id': loaded['paper_id'], 'job_id': job_id,
                  'digest': loaded['digest'], 'valid': True, 'applied': bool(apply), 'changes': len(review_document['changes']),
                  'review_status': 'source_reviewed' if old or apply else None, 'review_id': old['id'] if old else None,
                  'reviewed_at': old['created_at'] if old else None, 'model_calls': 0, 'cached': bool(old)}
        if not apply or old:
            return report
        if not _table(db, 'paper_analysis_reviews'):
            raise ReviewError('review_storage_not_initialized')
        review_id, now = uuid.uuid4().hex, service.stamp()
        usage = {}
        for key in ('input_tokens', 'output_tokens'):
            values = [value.get(key) for value in loaded['usages']]
            usage[key] = sum(values) if all(type(value) is int and value >= 0 for value in values) else None
        saved = {'content': localized['zh'], 'localized_content': localized, 'usage': usage, 'material': loaded['frozen']}
        result = service.combine_parts([saved])
        data = json.loads(loaded['job']['data'])
        data.pop('failure_reason', None)
        data.pop('failure_detail', None)
        data.update(review_status='source_reviewed', reviewed_at=now, review_id=review_id, chunk_progress={'completed': 1, 'total': 1})
        db.execute('INSERT INTO paper_analysis_reviews VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                   (review_id, job_id, loaded['paper_id'], loaded['digest'], document_hash, loaded['paper_version'],
                    loaded['source_hash'], _encoded(loaded['content']), _encoded(review_document), review_document['summary'], now))
        db.execute("UPDATE paper_analysis_parts SET status='completed',result=?,error_code=NULL,updated_at=? WHERE job_id=? AND part_index=?",
                   (_encoded(saved), now, job_id, loaded['part']['part_index']))
        db.execute("UPDATE paper_analysis_jobs SET status='completed',data=?,result=?,error_code=NULL,updated_at=? WHERE id=?",
                   (_encoded(data), _encoded(result), now, job_id))
        return {**report, 'review_id': review_id, 'reviewed_at': now}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Preview or publish explicit source corrections without model calls.')
    parser.add_argument('--paper', required=True)
    parser.add_argument('--job', required=True)
    parser.add_argument('--review-file', help='Explicit local JSON document of bounded source corrections.')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--output', help='Optional explicit local JSON output path.')
    args = parser.parse_args()
    try:
        settings = get_settings()
        if args.apply and not args.review_file:
            raise ReviewError('review_file_required')
        if args.review_file:
            with open(args.review_file, 'rb') as stream:
                raw = stream.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise ReviewError('invalid_review_document')
            report = publish(settings, args.paper, args.job, json.loads(raw), apply=args.apply)
        else:
            report = draft(settings, args.paper, args.job)
        output = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            with open(args.output, 'x', encoding='utf-8') as stream:
                stream.write(output + '\n')
            print(json.dumps({'written': True, 'model_calls': 0}))
        else:
            print(output)
        return 0
    except ReviewError as error:
        print(json.dumps({'error_code': error.code, 'model_calls': 0}))
        return 2
    except ProviderError as error:
        print(json.dumps({'error_code': error.code, 'failure_detail': automatic.failure_detail(error, error.code), 'model_calls': 0}))
        return 2
    except HTTPException as error:
        print(json.dumps({'error_code': error.detail.get('code', 'review_failed') if isinstance(error.detail, dict) else 'review_failed', 'model_calls': 0}))
        return 2
    except Exception:
        print(json.dumps({'error_code': 'review_failed', 'model_calls': 0}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
