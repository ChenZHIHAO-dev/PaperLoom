"""分析材料、校验和持久任务；写入与采集/私人笔记表隔离。"""
import hashlib
import json
import re
import uuid
from copy import deepcopy
from difflib import SequenceMatcher
from datetime import datetime, timezone

from fastapi import HTTPException

from ..db import connect
from ..papers.repository import get_paper
from .provider import generate, endpoint, profile, ProviderError, PROMPT_VERSION
from . import evidence

FIELDS = ('problem', 'evidence', 'method', 'validation')
CONDITIONS = ('models', 'hardware', 'workloads', 'metrics')
ERRORS = {
    'invalid_model_output': 'Model output failed source-evidence validation; original material is retained.',
    'provider_auth': 'The model provider rejected authentication. Ask an administrator to check configuration.',
    'provider_model_not_enabled': 'The provider account has not enabled this model. Ask an administrator to check model access.',
    'provider_model_restricted': 'The provider restricted this account or key from using the selected model. Check model access settings.',
    'provider_ip_restricted': 'The provider rejected this server IP. Ask an administrator to check the provider IP allowlist.',
    'provider_content_rejected': 'The provider rejected the request content. No automatic retry was made.',
    'provider_resource_frozen': 'The provider resource is frozen. Ask an administrator to check account and resource status.',
    'provider_model_blocked': 'The provider has blocked this model. Ask an administrator to check model availability and restrictions.',
    'provider_rate_limited': 'The model provider rate-limited this request. No automatic retry was made.',
    'provider_connection': 'The model request timed out or could not connect. Check before retrying; billing may be uncertain.',
    'provider_timeout': 'The model request exceeded its waiting deadline; no complete result was obtained. Billing may be uncertain; no automatic retry was made.',
    'provider_unavailable': 'The model provider could not complete the request.',
    'provider_redirect': 'The model endpoint redirected; no credentials were forwarded.',
    'invalid_configuration': 'The model endpoint configuration is invalid.',
    'invalid_model_response': 'The provider returned an unsupported response.',
    'incomplete_model_output': 'The model stopped before completing the structured output.',
    'interrupted': 'The service restarted before this job finished. No automatic retry was made.',
    'analysis_failed': 'Analysis could not finish. Existing material and previous results are retained.'}
ERRORS['analysis_budget_exhausted'] = 'The daily shared model-call allowance is exhausted; retry explicitly later.'
ERRORS['invalid_output_language'] = 'Generated prose did not meet the requested Chinese/English language contract.'
ERRORS['quality_review_failed'] = 'Automatic source review or final validation failed; the draft was not published and no further automatic model call is allowed.'
ERRORS['single_part_required'] = 'Whole-document analysis requires one complete input part; no model request was sent for this plan.'


def stamp():
    return datetime.now(timezone.utc).isoformat()


def initialize(path):
    with connect(path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS analysis_jobs (
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), paper_id TEXT NOT NULL REFERENCES papers(id),
            cache_key TEXT NOT NULL, status TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, result TEXT, error_code TEXT
        ); CREATE INDEX IF NOT EXISTS analysis_owner_cache ON analysis_jobs(user_id,cache_key);
        CREATE INDEX IF NOT EXISTS analysis_daily ON analysis_jobs(created_at);''')
        db.execute("UPDATE analysis_jobs SET status='interrupted',error_code='interrupted',updated_at=? WHERE status IN ('queued','running')", (stamp(),))
        initialize_budget(db)


def initialize_budget(db):
    """一次实际调用对应一条额度记录；跨公开/私人请求共用 SQLite 写锁。"""
    db.execute('''CREATE TABLE IF NOT EXISTS analysis_call_reservations (
        id TEXT PRIMARY KEY, owner_type TEXT NOT NULL, job_id TEXT NOT NULL,
        part_id TEXT NOT NULL, day TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(owner_type,job_id,part_id,day))''')
    db.execute('CREATE INDEX IF NOT EXISTS analysis_call_day ON analysis_call_reservations(day)')
    # 旧库任务只补一次历史计数，之后从调用记录而非任务数计算预算。
    for table, owner in [('analysis_jobs', 'private'), ('paper_analysis_jobs', 'public')]:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
            continue
        no_seed_charge = ''
        if owner == 'public' and db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_analysis_attempts'").fetchone():
            # A transferred API draft is a reference to an older paid call. If
            # constructing its review failed before HTTP, migration must not
            # manufacture a legacy charge for that explicitly no-network seed.
            no_seed_charge = ''' AND NOT EXISTS (
                SELECT 1 FROM paper_analysis_attempts a WHERE a.job_id=j.id AND a.attempt_index=0
                AND json_extract(a.request,'$.no_network')=1
                AND NOT EXISTS (SELECT 1 FROM paper_analysis_attempts b
                    WHERE b.job_id=j.id AND b.attempt_index=1 AND b.status<>'not_sent'))'''
        db.execute(f'''INSERT OR IGNORE INTO analysis_call_reservations
            SELECT '{owner}:'||j.id||':legacy', ?, j.id, '0', substr(j.created_at,1,10),
                   CASE WHEN j.status IN ('queued','superseded') THEN 'reserved' ELSE j.status END,j.created_at
            FROM {table} j WHERE NOT EXISTS
                (SELECT 1 FROM analysis_call_reservations c WHERE c.owner_type=? AND c.job_id=j.id)
                {no_seed_charge}''', (owner, owner))


def reserve_call(db, settings, owner, job_id, part_id='0', *, start=False):
    """调用者持有 BEGIN IMMEDIATE；不能用昨日未发送的预留绕过今日额度。"""
    today = stamp()[:10]
    row = db.execute('''SELECT * FROM analysis_call_reservations
        WHERE owner_type=? AND job_id=? AND part_id=? AND day=?''', (owner, job_id, str(part_id), today)).fetchone()
    if row:
        if start and row['status'] != 'reserved':
            return False
        if start:
            db.execute("UPDATE analysis_call_reservations SET status='started' WHERE id=?", (row['id'],))
        return True
    if used_budget(db) >= settings.analysis_daily_requests:
        return False
    db.execute('INSERT INTO analysis_call_reservations VALUES(?,?,?,?,?,?,?)',
               (uuid.uuid4().hex, owner, job_id, str(part_id), today, 'started' if start else 'reserved', stamp()))
    return True


def finish_call(db, owner, job_id, part_id, status):
    db.execute('''UPDATE analysis_call_reservations SET status=?
        WHERE owner_type=? AND job_id=? AND part_id=? AND status='started' ''',
        (status, owner, job_id, str(part_id)))


def configured(settings):
    try:
        endpoint(settings.analysis_api_base_url)
        profile()
        return bool(settings.analysis_api_key and settings.analysis_model)
    except ProviderError:
        return False


def used_budget(db):
    """今天已预留/发送的调用次数，失败和不确定请求仍占额度。此查询严格只读。"""
    today = stamp()[:10]
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='analysis_call_reservations'").fetchone():
        return db.execute('SELECT COUNT(*) FROM analysis_call_reservations WHERE day=?', (today,)).fetchone()[0]
    return db.execute('SELECT COUNT(*) FROM analysis_jobs WHERE created_at>=?', (today,)).fetchone()[0]


def split_material(material, max_chars):
    """覆盖所有正文块；大块按字符稳定拆分，保留原块 ID、URL 和真实页码。"""
    if max_chars is None or max_chars == 0:
        if not material.get('blocks'):
            raise ProviderError('analysis_failed')
        return [deepcopy(material)]
    if max_chars < 1:
        raise ProviderError('invalid_configuration')
    chunks, current, size = [], [], 0
    for block in material['blocks']:
        text = block['text']
        pieces = [text[offset:offset + max_chars] for offset in range(0, len(text), max_chars)]
        for index, text in enumerate(pieces):
            value = {**block, 'text': text}
            if len(pieces) > 1:
                value.update(id=f"{block['id']}~segment-{index + 1}", source_block_id=block['id'])
            if current and size + len(text) + 2 > max_chars:
                chunks.append({**material, 'blocks': current})
                current, size = [], 0
            current.append(value)
            size += len(text) + (2 if len(current) > 1 else 0)
    if current:
        chunks.append({**material, 'blocks': current})
    if not chunks:
        raise ProviderError('analysis_failed')
    return chunks


def _combine_parts(parts):
    """只合并已验证片段，不再次生成跨块推论；保留来源与相互矛盾的原始叙述。"""
    content = {}
    for group, fields in [('sections', FIELDS), ('conditions', CONDITIONS)]:
        content[group] = {}
        for field in fields:
            fragments, seen, evidence = [], set(), {}
            for index, part in enumerate(parts):
                item = part['content'][group][field]
                if item['status'] != 'supported':
                    continue
                for fragment in item.get('fragments') or [{'text': item['text'], 'evidence': item['evidence']}]:
                    fingerprint = json.dumps(fragment, sort_keys=True, ensure_ascii=False)
                    if fingerprint in seen:
                        continue
                    seen.add(fingerprint)
                    fragments.append({**fragment, 'chunk_index': index})
                    for quote in fragment['evidence']:
                        evidence[json.dumps(quote, sort_keys=True, ensure_ascii=False)] = quote
            texts = list(dict.fromkeys(fragment['text'] for fragment in fragments))
            content[group][field] = {'status': 'supported' if fragments else 'not_reported',
                                     'text': '\n\n'.join(texts), 'evidence': list(evidence.values())}
            if len(fragments) > 1 or any('fragments' in part['content'][group][field] for part in parts):
                content[group][field]['fragments'] = fragments
    usage = {}
    for key in ('input_tokens', 'output_tokens'):
        values = [(part.get('usage') or {}).get(key) for part in parts]
        usage[key] = sum(values) if all(type(value) is int and value >= 0 for value in values) else None
    blocks = {}
    for part in parts:
        for block in part['material']['blocks']:
            if block['id'] in blocks and blocks[block['id']] != block:
                raise ProviderError('invalid_model_output')
            blocks[block['id']] = block
    return {**content, 'validation': 'structure_and_quotes_checked',
            'material_blocks': list(blocks.values()), 'usage': usage}


def combine_parts(parts):
    """一次付费分析的双语版本分别确定性合并，规范正文始终为中文。"""
    if any('localized_content' in part for part in parts):
        if not all(set(part.get('localized_content') or {}) == {'zh', 'en'} for part in parts):
            raise ProviderError('invalid_model_output')
        results = {language: _combine_parts([{**part, 'content': part['localized_content'][language]} for part in parts])
                   for language in ('zh', 'en')}
        return {**results['zh'], 'localizations': results, 'output_languages': ['zh', 'en'],
                'evidence_protocol': evidence.PROTOCOL if all(part['material'].get('evidence_protocol') == evidence.PROTOCOL for part in parts) else 'legacy-quotes',
                'language_validation': 'paragraph-language-and-shared-evidence-v1'}
    return _combine_parts(parts)


def material_for(paper, scope='abstract', excerpt=None, max_chars=24000):
    text = str(excerpt or '').strip() if scope == 'excerpt' else str(paper.get('abstract') or '').strip()
    if not text:
        raise HTTPException(422, detail={'code': 'material_unavailable', 'message': 'An abstract or supplied excerpt is required.'})
    if max_chars and len(text) > max_chars:
        raise HTTPException(422, detail={'code': 'material_too_large', 'message': 'The selected material exceeds the configured limit.'})
    paragraphs = [value.strip() for value in re.split(r'\n\s*\n', text) if value.strip()]
    blocks = [{'id': f'{scope}-{i+1}', 'text': value,
               'label': ('Abstract' if scope == 'abstract' else 'Supplied excerpt') + f' · {i+1}'}
              for i, value in enumerate(paragraphs)]
    digest = hashlib.sha256(json.dumps(blocks, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {'title': paper['title'], 'authors': paper.get('authors', []), 'scope': scope, 'blocks': blocks,
            'source_hash': digest, 'paper_version': paper.get('source_version') or paper.get('updated_at') or 'unversioned',
            'abstract_is_excerpt': bool(paper.get('abstract_is_excerpt')) if scope == 'abstract' else True}


def _verbatim_window(quote, blocks):
    """正文跨块/脚注省略：所有非空白引文字符必须被顺序覆盖，返回真实原文片段。"""
    identifiers = list(blocks)
    index = identifiers.index(quote['block_id'])
    selected = identifiers[index:index + 3]
    source = ' '.join(blocks[identifier] for identifier in selected)
    if len(source) > 8000:
        return None
    value = quote['quote']
    matcher = SequenceMatcher(None, source, value, autojunk=False)
    if any(value[j1:j2].strip() for op, i1, i2, j1, j2 in matcher.get_opcodes() if op in {'insert', 'replace'}):
        return None
    matches = [match for match in matcher.get_matching_blocks() if match.size]
    if not matches or matches[0].a >= len(blocks[selected[0]]):
        return None
    offsets, offset = [], 0
    for identifier in selected:
        offsets.append((identifier, offset, offset + len(blocks[identifier])))
        offset += len(blocks[identifier]) + 1
    evidence = []
    for match in matches:
        for identifier, start, end in offsets:
            lo, hi = max(start, match.a), min(end, match.a + match.size)
            if hi <= lo or not source[lo:hi].strip():
                continue
            piece = source[lo:hi].strip()
            if len(piece) < 12:
                return None
            evidence.append({'block_id': identifier, 'quote': piece})
    return evidence or None


def validate_output(content, material, *, max_text_chars=4000, max_evidence=8):
    """验证结构、逐字依据及数字存在性；不将这些检查称为事实核验。"""
    content = deepcopy(content)
    if not isinstance(content, dict) or set(content) != {'sections', 'conditions'}:
        raise ProviderError('invalid_model_output')
    blocks = {value['id']: value['text'] for value in material['blocks']}
    for group, fields in [('sections', FIELDS), ('conditions', CONDITIONS)]:
        if not isinstance(content[group], dict) or set(content[group]) != set(fields):
            raise ProviderError('invalid_model_output')
        for field in fields:
            item = content[group][field]
            if not isinstance(item, dict) or set(item) != {'status', 'text', 'evidence'}:
                raise ProviderError('invalid_model_output')
            text, quotes = item['text'], item['evidence']
            if not isinstance(text, str) or len(text) > max_text_chars or not isinstance(quotes, list) or len(quotes) > max_evidence:
                raise ProviderError('invalid_model_output')
            if item['status'] == 'not_reported':
                if text or quotes:
                    raise ProviderError('invalid_model_output')
                continue
            if item['status'] != 'supported' or not text.strip() or not quotes:
                raise ProviderError('invalid_model_output')
            normalized = []
            for quote in quotes:
                if isinstance(quote, dict) and set(quote) == {'block_id', 'quote'} and isinstance(quote.get('quote'), str):
                    block = blocks.get(quote.get('block_id'), '') if isinstance(quote.get('block_id'), str) else ''
                    value = quote['quote']
                    if block and value.strip() and value not in block:
                        matches = [identifier for identifier, source in blocks.items() if value in source]
                        if len(matches) == 1:
                            # 模型若误把相邻标题ID当段落ID，只以唯一逐字匹配重定位。
                            quote = {'block_id': matches[0], 'quote': value}
                            block = blocks[matches[0]]
                        elif len(matches) > 1:
                            raise ProviderError('invalid_model_output')
                    if value not in block and re.search(r'\.{3}|…', value):
                        pieces = [piece.strip() for piece in re.split(r'\.{3}|…', value) if piece.strip()]
                        cursor, found = 0, bool(pieces)
                        for piece in pieces:
                            position = block.find(piece, cursor)
                            if len(piece) < 12 or position < 0:
                                found = False
                                break
                            cursor = position + len(piece)
                        if found:
                            # 只将可验证的原文省略拆成多条逐字引文，不补写缺失文字。
                            normalized.extend({'block_id': quote['block_id'], 'quote': piece} for piece in pieces)
                            continue
                    if block and value.strip() and value not in block:
                        pieces = _verbatim_window(quote, blocks)
                        if pieces:
                            normalized.extend(pieces)
                            continue
                normalized.append(quote)
            item['evidence'] = quotes = normalized
            if len(quotes) > max_evidence:
                raise ProviderError('invalid_model_output')
            for quote in quotes:
                if (not isinstance(quote, dict) or set(quote) != {'block_id', 'quote'}
                        or not isinstance(quote['block_id'], str) or not isinstance(quote['quote'], str)
                        or not quote['quote'].strip() or len(quote['quote']) > 4000
                        or quote['quote'] not in blocks.get(quote['block_id'], '')):
                    raise ProviderError('invalid_model_output')
            source = ' '.join(quote['quote'] for quote in quotes)
            numeric = r'\d+(?:[.,]\d+)*'
            if not set(re.findall(numeric, text)) <= set(re.findall(numeric, source)):
                raise ProviderError('invalid_model_output')
    return content


def _technical_phrase(text):
    """短技术名/硬件型号可保留原文；普通整句英文不能充当中文说明。"""
    if re.search(r'[\u3400-\u9fff]', text):
        return False
    words = re.findall(r'[A-Za-z][A-Za-z0-9_.+/-]*|\d+(?:[.,]\d+)*', text)
    units = {'gpu', 'gpus', 'cpu', 'cpus', 'ms', 's', 'gb', 'tb', 'mb', 'hz', 'mhz', 'ghz', 'fp16', 'fp32', 'bf16'}
    return bool(words) and len(words) <= 8 and len(text) <= 120 and all(
        word.isdigit() or word.lower() in units or word.isupper() or bool(re.search(r'\d|[a-z][A-Z]', word)) for word in words)


def validate_language(text, language):
    """逐个非技术段检查生成语言；显式技术代码/原文引文保持原语言。"""
    substantive = False
    for paragraph in [line.strip() for line in re.split(r'\n+', text) if line.strip()]:
        clean = re.sub(r'`[^`]*`|https?://\S+|“[^”]*”|"[^"\n]*"', '', paragraph)
        clean = re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', clean)
        if not clean.strip():
            terms = re.findall(r'`([^`]*)`', paragraph)
            if terms and all(_technical_phrase(term) for term in terms):
                substantive = True
            continue
        if _technical_phrase(clean):
            substantive = True
            continue
        han = len(re.findall(r'[\u3400-\u9fff]', clean))
        latin = len(re.findall(r'[A-Za-z]', clean))
        if language == 'zh' and (han < 2 or han / max(1, han + latin) < .15):
            raise ProviderError('invalid_output_language')
        if language == 'en' and (not latin or (han >= 3 and han / max(1, han + latin) >= .15)):
            raise ProviderError('invalid_output_language')
        substantive = True
    if not substantive:
        raise ProviderError('invalid_output_language')


def validate_bilingual_output(generated, material):
    """两语分别校验来源，再要求同一字段状态/引文/数值一致，防语言切换改事实。"""
    if material.get('evidence_protocol') == evidence.PROTOCOL:
        return evidence.resolve_claims(generated.get('content'), material)
    localized = generated.get('localized_content') if isinstance(generated, dict) else None
    if not isinstance(localized, dict) or set(localized) != {'zh', 'en'}:
        raise ProviderError('invalid_model_output')
    # 整篇模式不沿用旧私人节选的4k说明/8条依据限制；总响应仍受提供商适配层大小边界约束。
    outputs = {language: validate_output(localized[language], material, max_text_chars=250000, max_evidence=256)
               for language in ('zh', 'en')}
    for group, fields in [('sections', FIELDS), ('conditions', CONDITIONS)]:
        for field in fields:
            left, right = outputs['zh'][group][field], outputs['en'][group][field]
            if left['status'] != right['status'] or left['evidence'] != right['evidence']:
                raise ProviderError('invalid_model_output')
            if left['status'] == 'supported':
                for language in ('zh', 'en'):
                    validate_language(outputs[language][group][field]['text'], language)
                if set(re.findall(r'\d+(?:[.,]\d+)*', left['text'])) != set(re.findall(r'\d+(?:[.,]\d+)*', right['text'])):
                    raise ProviderError('invalid_model_output')
    return outputs


def _public(row, paper=None):
    if not row:
        return None
    value = {**json.loads(row['data']), 'id': row['id'], 'paper_id': row['paper_id'], 'status': row['status'],
             'created_at': row['created_at'], 'updated_at': row['updated_at'], 'error_code': row['error_code'],
             'error': ERRORS.get(row['error_code']) if row['error_code'] else None,
             'result': json.loads(row['result']) if row['result'] else None}
    if paper:
        current = paper.get('source_version') or paper.get('updated_at') or 'unversioned'
        value['stale'] = current != value['paper_version']
        if value['material_scope'] == 'abstract':
            abstract = str(paper.get('abstract') or '').strip()
            value['stale'] |= not abstract or material_for(paper, max_chars=max(24000, len(abstract)))['source_hash'] != value['source_hash']
    return value


def read_job(path, user_id, job_id):
    with connect(path) as db:
        row = db.execute('SELECT * FROM analysis_jobs WHERE id=? AND user_id=?', (job_id, user_id)).fetchone()
    if not row:
        raise HTTPException(404, detail={'code': 'analysis_not_found', 'message': 'Analysis job not found.'})
    return _public(row, get_paper(path, row['paper_id']))


def paper_status(settings, user, paper_id, language):
    paper = get_paper(settings.database_path, paper_id)
    if not paper:
        raise HTTPException(404, detail={'code': 'paper_not_found', 'message': 'Paper not found.'})
    with connect(settings.database_path) as db:
        rows = db.execute('SELECT * FROM analysis_jobs WHERE user_id=? AND paper_id=? ORDER BY rowid DESC',
                          (user['id'], paper['id'])).fetchall()
    latest = next((row for row in rows if json.loads(row['data'])['language'] == language), None)
    return {'configured': configured(settings), 'enabled': settings.analysis_enabled,
            'can_generate': user['role'] == 'admin' and settings.analysis_enabled and configured(settings),
            'limits': {'max_chars': settings.analysis_max_chars, 'max_output_tokens': settings.analysis_max_output_tokens,
                       'daily_requests': settings.analysis_daily_requests}, 'latest': _public(latest, paper)}


def start(app, user, paper_id, request):
    settings = app.state.settings
    paper = get_paper(settings.database_path, paper_id)
    if not paper:
        raise HTTPException(404, detail={'code': 'paper_not_found', 'message': 'Paper not found.'})
    material = material_for(paper, request.material_scope, request.excerpt, settings.analysis_max_chars)
    policy = {'model': settings.analysis_model, 'endpoint': settings.analysis_api_base_url,
              'prompt': PROMPT_VERSION, 'language': request.language, 'output_limit': settings.analysis_max_output_tokens,
              'provider_profile': profile()}
    key = hashlib.sha256(json.dumps([paper['id'], material, policy], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT * FROM analysis_jobs WHERE user_id=? AND cache_key=? ORDER BY rowid DESC LIMIT 1', (user['id'], key)).fetchone()
        if old and (old['status'] in {'queued', 'running', 'completed'} or not request.retry):
            return {'job': _public(old, paper), 'cached': True}
        if not settings.analysis_enabled or not configured(settings):
            raise HTTPException(503, detail={'code': 'analysis_not_configured', 'message': 'An administrator must configure and enable the analysis model.'})
        used = used_budget(db)
        if used >= settings.analysis_daily_requests:
            raise HTTPException(429, detail={'code': 'analysis_budget_exhausted', 'message': 'The daily analysis request budget is exhausted.'})
        job_id, now = uuid.uuid4().hex, stamp()
        data = {'language': request.language, 'material_scope': request.material_scope,
                'paper_version': material['paper_version'], 'source_hash': material['source_hash'],
                'model': settings.analysis_model, 'prompt_version': PROMPT_VERSION,
                'material_is_excerpt': material['abstract_is_excerpt']}
        db.execute('INSERT INTO analysis_jobs VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (job_id, user['id'], paper['id'], key, 'queued', json.dumps(data), now, now, None, None))
        reserve_call(db, settings, 'private', job_id)
    try:
        app.state.analysis_executor.submit(run, settings, job_id, material, request.language)
    except RuntimeError:
        with connect(settings.database_path) as db:
            db.execute("UPDATE analysis_jobs SET status='interrupted',error_code='interrupted',updated_at=? WHERE id=?", (stamp(), job_id))
    return {'job': read_job(settings.database_path, user['id'], job_id), 'cached': False}


def run(settings, job_id, material, language):
    with connect(settings.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT status FROM analysis_jobs WHERE id=?", (job_id,)).fetchone()
        if not row or row['status'] != 'queued':
            return
        if not reserve_call(db, settings, 'private', job_id, start=True):
            db.execute("UPDATE analysis_jobs SET status='failed',error_code='analysis_budget_exhausted',updated_at=? WHERE id=?", (stamp(), job_id))
            return
        claimed = db.execute("UPDATE analysis_jobs SET status='running',updated_at=? WHERE id=? AND status='queued'", (stamp(), job_id)).rowcount
    if not claimed:
        return
    try:
        generated = generate(settings, material, language)
        content = validate_output(generated['content'], material)
        usage = generated.get('usage') or {}
        result = {**content, 'validation': 'structure_and_quotes_checked', 'material_blocks': material['blocks'],
                  'usage': {key: value if type(value := usage.get(key)) is int and value >= 0 else None
                            for key in ['input_tokens', 'output_tokens']}}
        with connect(settings.database_path) as db:
            finish_call(db, 'private', job_id, '0', 'completed')
            db.execute("UPDATE analysis_jobs SET status='completed',updated_at=?,result=? WHERE id=? AND status='running'", (stamp(), json.dumps(result, ensure_ascii=False), job_id))
    except Exception as exc:
        code = exc.code if isinstance(exc, ProviderError) and exc.code in ERRORS else 'analysis_failed'
        with connect(settings.database_path) as db:
            finish_call(db, 'private', job_id, '0', 'failed')
            db.execute("UPDATE analysis_jobs SET status='failed',updated_at=?,error_code=? WHERE id=? AND status='running'", (stamp(), code, job_id))
