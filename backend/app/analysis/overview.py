"""个人分析概览的只读投影；成功数来自实际调用，不把缓存用量当新完成。"""

from ..db import connect
from . import control_settings as controls, management, service, usage


def _json(column, path):
    """只读取调用方固定的安全元数据字段，不加载正文/响应/私钥。"""
    return f"CASE WHEN json_valid({column}) THEN json_extract({column},'{path}') END"


def _true(column, path):
    return f"CASE WHEN json_valid({column}) THEN json_type({column},'{path}')='true' ELSE 0 END"


def _usage_fields(column, prefix='$.usage', *, unless_attempts=False):
    fields = []
    for name in ('input_tokens', 'output_tokens', 'prompt_tokens', 'completion_tokens', 'total_tokens'):
        path = prefix + '.' + name
        # SQLite 将 JSON true 也投影为整数 1；必须先核对 JSON 类型，
        # 否则未知 token 与实际测得的 0/1 变化可能被版本哈希漏掉。
        value = (f"CASE WHEN json_valid({column}) THEN CASE WHEN json_type({column},'{path}')='integer' "
                 f"THEN json_extract({column},'{path}') END END")
        if unless_attempts:
            value = f"CASE WHEN NOT EXISTS (SELECT 1 FROM paper_analysis_attempts a WHERE a.job_id=j.id) THEN {value} END"
        fields.append(value + ' AS u_' + name)
    return ','.join(fields)


def _safe_usage(row):
    row = dict(row)
    row['recorded_usage'] = {}
    for name in ('input_tokens', 'output_tokens', 'prompt_tokens', 'completion_tokens', 'total_tokens'):
        value = row.pop('u_' + name, None)
        row['recorded_usage'][name] = value if type(value) is int and value >= 0 else None
    return row


def owned_jobs(db, user_id):
    """历史共享任务只按显式归属计入，不因公开可读而算给别的账户。"""
    rows = []
    common = """j.id,j.paper_id,j.status,j.created_at,j.updated_at,j.error_code,
        {stage} AS stage,{api} AS api_progress,{chunks} AS chunk_progress,
        {model} AS model,{scope} AS material_scope,{format} AS source_format,
        {title} AS title""".format(
            stage=_json('j.data', '$.analysis_stage'), api=_json('j.data', '$.api_progress'),
            chunks=_json('j.data', '$.chunk_progress'), model=_json('j.data', '$.model'),
            scope=_json('j.data', '$.material_scope'), format=_json('j.data', '$.material_metadata.format'),
            title=f"COALESCE({_json('p.data', '$.title')},{_json('j.data', '$.paper_title')})")
    if usage._exists(db, 'paper_analysis_jobs') and usage._exists(db, 'analysis_job_owners'):
        tokens = _usage_fields('j.result', unless_attempts=usage._exists(db, 'paper_analysis_attempts'))
        rows.extend(_safe_usage(row) for row in db.execute(f"""SELECT {common},{tokens},'personal' AS scope,o.visibility
            FROM paper_analysis_jobs j JOIN analysis_job_owners o ON o.job_id=j.id
            LEFT JOIN papers p ON p.id=j.paper_id WHERE o.user_id=?""", (user_id,)))
    if usage._exists(db, 'analysis_jobs'):
        rows.extend(_safe_usage(row) for row in db.execute(f"""SELECT {common},{_usage_fields('j.result')},'private' AS scope,'personal' AS visibility
            FROM analysis_jobs j LEFT JOIN papers p ON p.id=j.paper_id WHERE j.user_id=?""", (user_id,)))
    return sorted(rows, key=lambda row: (row['scope'], row['id']))


def task_rows(db, user_id, *, jobs=None):
    """与管理列表合并规则一致：未落入实际任务表的准备记录只出现一次。"""
    rows = owned_jobs(db, user_id) if jobs is None else list(jobs)
    present = {(row['scope'], row['id']) for row in rows}
    if usage._exists(db, 'analysis_managed_tasks'):
        controls_rows = db.execute(f"""SELECT c.id,c.paper_id,c.scope,c.status,c.created_at,c.updated_at,
            c.error_code,c.parent_job_id,{_json('c.data', '$.model')} AS model,
            {_json('c.data', '$.material_scope')} AS material_scope,
            COALESCE({_json('p.data', '$.title')},{_json('c.data', '$.paper_title')}) AS title
            FROM analysis_managed_tasks c LEFT JOIN papers p ON p.id=c.paper_id
            WHERE c.user_id=? AND c.action<>'cancel'""", (user_id,))
        rows.extend(dict(row) for row in controls_rows if (row['scope'], row['id']) not in present)
    return sorted(rows, key=lambda row: (row['scope'], row['id']))


def attempt_rows(db, user_id):
    """提取计费/统计用标志，不把模型输入或原始回答带入事件检测。"""
    if not usage._exists(db, 'paper_analysis_attempts') or not usage._exists(db, 'analysis_job_owners'):
        return []
    return [_safe_usage(row) for row in db.execute(f"""SELECT a.job_id,a.part_index,a.attempt_index,
        a.status,a.created_at,a.updated_at,
        {_true('a.request', '$.no_network')} AS no_network,
        {_true('a.response', '$.reused_no_network')} AS reused_no_network,
        {_json('a.response', '$.usage_origin')} AS usage_origin,
        {_usage_fields('a.response')}
        FROM paper_analysis_attempts a JOIN analysis_job_owners o ON o.job_id=a.job_id
        WHERE o.user_id=? ORDER BY a.job_id,a.part_index,a.attempt_index""", (user_id,))]


def reservation_rows(db, user_id):
    """按任务实际归属读取账户账本，包括还未落到执行表的手动预留。"""
    if not usage._exists(db, 'analysis_call_reservations'):
        return []
    clauses, parameters = [], []
    if usage._exists(db, 'analysis_job_owners'):
        clauses.append("""(c.owner_type='public' AND EXISTS (
            SELECT 1 FROM analysis_job_owners o WHERE o.job_id=c.job_id AND o.user_id=?))""")
        parameters.append(user_id)
    if usage._exists(db, 'chat_turns'):
        clauses.append("""(c.owner_type='chat' AND EXISTS (
            SELECT 1 FROM chat_turns t WHERE t.id=c.job_id AND t.user_id=?))""")
        parameters.append(user_id)
    if usage._exists(db, 'card_draft_calls'):
        clauses.append("""(c.owner_type='card' AND EXISTS (
            SELECT 1 FROM card_draft_calls t WHERE t.id=c.job_id AND t.user_id=?))""")
        parameters.append(user_id)
    if usage._exists(db, 'reader_translation_jobs'):
        clauses.append("""(c.owner_type='translation' AND EXISTS (
            SELECT 1 FROM reader_translation_jobs t WHERE t.id=c.job_id AND t.user_id=?))""")
        parameters.append(user_id)
    if usage._exists(db, 'analysis_jobs'):
        clauses.append("""(c.owner_type='private' AND EXISTS (
            SELECT 1 FROM analysis_jobs j WHERE j.id=c.job_id AND j.user_id=?))""")
        parameters.append(user_id)
    if usage._exists(db, 'analysis_managed_tasks'):
        clauses.append("""EXISTS (SELECT 1 FROM analysis_managed_tasks m
            WHERE m.id=c.job_id AND m.user_id=? AND m.action<>'cancel'
            AND ((m.scope='personal' AND c.owner_type='public') OR (m.scope='private' AND c.owner_type='private')))""")
        parameters.append(user_id)
    if not clauses:
        return []
    return [dict(row) for row in db.execute("""SELECT c.id,c.owner_type,c.job_id,c.part_id,c.day,c.status,c.created_at
        FROM analysis_call_reservations c WHERE """ + ' OR '.join(clauses) + ' ORDER BY c.id', parameters)]


def chat_usage_rows(db, user_id):
    """Safe chat accounting versions; partial reply changes do not invalidate usage."""
    if not usage._exists(db, 'chat_turns'):
        return []
    return [_safe_usage(row) for row in db.execute(f"""SELECT j.id,j.model,j.status,j.created_at,
        {_usage_fields('j.usage', prefix='$')} FROM chat_turns j WHERE j.user_id=? ORDER BY j.id""", (user_id,))]


def translation_usage_rows(db, user_id):
    """Project ledger-backed model and token values; translation progress is separate."""
    if not usage._exists(db, 'reader_translation_jobs') or not usage._exists(db, 'analysis_call_reservations'):
        return []
    return [_safe_usage(row) for row in db.execute(f"""SELECT j.id,j.model,
        {_usage_fields('j.usage', prefix='$')} FROM reader_translation_jobs j WHERE j.user_id=?
        AND EXISTS (SELECT 1 FROM analysis_call_reservations c
            WHERE c.owner_type='translation' AND c.job_id=j.id)
        ORDER BY j.id""", (user_id,))]


def actual_attempt(row):
    return (row['status'] in usage.ACTUAL_STATUSES and row['no_network'] != 1
            and row['reused_no_network'] != 1 and row['usage_origin'] != 'reused_no_network')


def completed_count(jobs, attempts, reservations, day):
    """按 UTC 完成日和 paper_id 去重；跨午夜开始但今日完成仍属于今日。"""
    by_job = {}
    for row in attempts:
        by_job.setdefault(row['job_id'], []).append(row)
    completed_calls = {(row['owner_type'], row['job_id']) for row in reservations if row['status'] == 'completed'}
    papers = set()
    for job in jobs:
        if job['status'] != 'completed' or usage._day(job['updated_at']) != day:
            continue
        if job['scope'] == 'personal' and job['id'] in by_job:
            # 一旦有逐次调用记录，全部都是种子/缓存也不能再回退旧账本。
            paid = any(row['status'] == 'completed' and actual_attempt(row) for row in by_job[job['id']])
        else:
            paid = ('private' if job['scope'] == 'private' else 'public', job['id']) in completed_calls
        if paid:
            papers.add(job['paper_id'])
    return len(papers)


def completed_papers(db, user_id, day):
    return completed_count(owned_jobs(db, user_id), attempt_rows(db, user_id), reservation_rows(db, user_id), day)


def summary(base, user_id):
    """概览不修改配置/队列，不获取来源，也不触发模型生成。"""
    config = controls.get_config(base, user_id)
    ready = service.configured(controls.effective(base, user_id))
    budget = config['budget']
    with connect(base.database_path) as db:
        db.execute('BEGIN')
        jobs = owned_jobs(db, user_id)
        groups = management.group_counts(task_rows(db, user_id, jobs=jobs))
        count = completed_count(jobs, attempt_rows(db, user_id), reservation_rows(db, user_id), budget['day'])
    return {'budget': budget,
            'automation': {'enabled': config['config']['enabled'], 'ready': ready, 'revision': config['revision']},
            'today': {'day': budget['day'], 'analyzed_papers': count}, 'groups': groups}
