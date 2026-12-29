"""单篇草稿的材料选择。只向两个固定的公开元数据接口请求，绝不打开任意用户网址。"""

import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from fastapi import HTTPException

from ..analysis import automatic, materials, provider
from ..db import connect
from ..public_http import PublicHTTPSHandler
from ..sources.adapters import parse_arxiv
from ..sources.openreview import ID_PATTERN
from .models import reject

MAX_BYTES = 1024 * 1024


def _reference(url):
    """从用户链接提取标识，再单独构建 API 地址，避免携带额外查询参数和凭据。"""
    try:
        parts = urlsplit(url)
        if parts.scheme not in {'https', 'http'} or parts.username is not None or parts.port is not None:
            return None
        path = parts.path.rstrip('/')
        if parts.hostname in {'arxiv.org', 'www.arxiv.org'}:
            match = re.fullmatch(r'/(?:abs|pdf)/((?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-z.-]*/[0-9]{7})(?:v[0-9]+)?)(?:\.pdf)?', path)
            if match:
                return 'arxiv', match[1]
        if parts.hostname == 'openreview.net' and path in {'/forum', '/pdf'}:
            ids = parse_qs(parts.query, keep_blank_values=True).get('id', [])
            if len(ids) == 1 and ID_PATTERN.fullmatch(ids[0]):
                return 'openreview', ids[0]
    except ValueError:
        pass
    return None


def _fetch(url):
    opener = build_opener(ProxyHandler({}), PublicHTTPSHandler(), provider.NoRedirects())
    request = Request(url, headers={'User-Agent': 'PaperLoom/0.1 single-paper metadata'})
    with opener.open(request, timeout=12) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError()
    return data


def _remote(platform, identifier):
    if platform == 'arxiv':
        data = _fetch('https://export.arxiv.org/api/query?' + urlencode({'id_list': identifier, 'max_results': 1}))
        if b'<!DOCTYPE' in data.upper():
            raise ValueError()
        papers = parse_arxiv(data)
        if len(papers) != 1 or identifier not in (papers[0]['arxiv_id'], papers[0]['source_version']):
            raise ValueError()
        return papers[0]['title'], papers[0]['abstract']
    data = _fetch('https://api2.openreview.net/notes?' + urlencode({'id': identifier}))
    note, = json.loads(data)['notes']
    if (note.get('id') != identifier or note.get('forum') != identifier or note.get('replyto') is not None
            or note.get('ddate') is not None or note.get('tddate') is not None
            or not isinstance(note.get('readers'), list) or 'everyone' not in note['readers']):
        raise ValueError()
    return note['content']['title']['value'], note['content']['abstract']['value']


def cached(base, *, paper_id=None, reference=None):
    """只读已持有的公开全文或完整摘要，绝不读取其他账户的收藏、上传或 AI 解读。"""
    if reference:
        platform, identifier = reference
        paper_id = (re.sub(r'v\d+$', '', identifier).replace('/', '-') if platform == 'arxiv'
                    else 'openreview-' + identifier)
    if not paper_id:
        return None
    try:
        with connect(base.database_path) as db:
            paper = automatic.raw_paper(db, paper_id)
        if reference and platform == 'arxiv' and re.search(r'v\d+$', identifier):
            if paper.get('source_version') != identifier:
                return None
        material = materials.select(base, paper)
        return {'title': paper['title'], 'scope': material['scope'], 'blocks': material['blocks']}
    except HTTPException:
        return None


def draft_source(base, url, markdown):
    if markdown:
        return {'scope': 'user_notes', 'text': markdown}
    reference = _reference(url)
    if not reference:
        reject('unsupported_card_source')
    material = cached(base, reference=reference)
    if material:
        return material
    try:
        title, abstract = _remote(*reference)
        if all(isinstance(item, str) and item.strip() for item in (title, abstract)):
            return {'title': title.strip(), 'scope': 'abstract', 'text': abstract.strip()}
    except Exception:
        # 上游的地址、响应体以及网络异常不进入客户端。失败后可由本人改贴笔记。
        pass
    reject('material_unavailable')


def chat_material(base, card):
    """首次明确提问时冻结卡片与当前可得的论文材料，后续轮次不再次抓取。"""
    paper_id = card['paper_id']
    original = (cached(base, paper_id=paper_id) if paper_id != card['id']
                else cached(base, reference=_reference(card['url'])))
    return {
        'scope': 'card',
        'metadata': {'format': 'editorial_card', 'source_url': card['url']},
        'review': {key: card[key] for key in ('title_zh', 'title_en', 'markdown', 'motivation', 'method', 'results')
                   if card.get(key)},
        'original': original,
    }
