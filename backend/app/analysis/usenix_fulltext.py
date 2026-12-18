"""Narrow official OSDI presentation-to-paper mapping; no guessed downloads."""
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

_LANDING = re.compile(r'^/conference/(osdi\d{2})/presentation/([A-Za-z0-9_-]{1,128})/?$')
_EXCLUDED = re.compile(r'(?:^|[-_.])(?:slides?|presentation|supplementary|supplemental|appendix|artifact)(?:[-_.]|$)', re.I)


class ResolutionError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def registered_landing(value):
    if not isinstance(value, str) or any(ord(char) <= 32 for char in value):
        return False
    try:
        parsed = urlsplit(value)
        return bool(parsed.scheme == 'https' and parsed.hostname in {'www.usenix.org', 'usenix.org'}
            and parsed.port in (None, 443) and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment and _LANDING.fullmatch(parsed.path))
    except ValueError:
        return False


def landing_url(paper):
    return next((value for key in ('source_url', 'url')
                 if registered_landing(value := paper.get(key))), '')


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.metadata, self.links = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == 'meta' and str(attrs.get('name') or attrs.get('property') or '').lower() == 'citation_pdf_url':
            self.metadata.append(attrs.get('content') or '')
        elif tag.lower() == 'a':
            self.links.append(attrs.get('href') or '')


def pdf_from_html(body, landing):
    from . import materials
    if not registered_landing(landing) or not isinstance(body, bytes):
        raise ResolutionError('unsafe_url')
    match = _LANDING.fullmatch(urlsplit(landing).path)
    edition, slug = match.groups()
    parser = _Links()
    parser.feed(body.decode('utf-8', errors='replace'))

    def candidate(value, exact=False):
        if not isinstance(value, str) or not value.strip():
            return None
        url = urljoin(landing, value.strip())
        try:
            materials.safe_url(url, 'pdf')
        except materials.MaterialError:
            return None
        parsed = urlsplit(url)
        if parsed.hostname not in {'www.usenix.org', 'usenix.org'}:
            return None
        filename = parsed.path.rsplit('/', 1)[-1]
        if not filename.lower().startswith(edition.lower() + '-') or _EXCLUDED.search(filename):
            return None
        if exact and filename.lower() not in {f'{edition}-{slug}.pdf'.lower(), f'{edition}-paper-{slug}.pdf'.lower()}:
            return None
        return url

    meta = set(filter(None, (candidate(value) for value in parser.metadata)))
    if len(meta) == 1:
        return next(iter(meta))
    if len(meta) > 1:
        raise ResolutionError('ambiguous_full_text_link')
    links = set(filter(None, (candidate(value, exact=True) for value in parser.links)))
    if len(links) == 1:
        return next(iter(links))
    raise ResolutionError('ambiguous_full_text_link' if links else 'usenix_pdf_not_found')


def resolve(settings, paper, fetch_transport):
    from . import materials
    landing = landing_url(paper)
    if not landing:
        raise materials.MaterialError('no_full_text_link')
    response = fetch_transport(settings, materials.safe_url(landing, 'html'), 'html')
    if not isinstance(response, dict) or not isinstance(response.get('body'), bytes):
        raise materials.MaterialError('invalid_content_type')
    if len(response['body']) > materials.MAX_BYTES['html']:
        raise materials.MaterialError('response_too_large')
    if response.get('url', landing) != landing:
        raise materials.MaterialError('redirect_blocked')
    mime = str(response.get('content_type', '')).split(';', 1)[0].strip().lower()
    if mime not in {'text/html', 'application/xhtml+xml'}:
        raise materials.MaterialError('invalid_content_type')
    try:
        return pdf_from_html(response['body'], landing)
    except ResolutionError as error:
        raise materials.MaterialError(error.code) from None
