"""Official-link resolver fixtures only; no HTTP, deployed DB or model calls."""
import json
import time
from copy import deepcopy
from urllib.error import HTTPError

import pytest

from app.analysis import materials, usenix_fulltext
from app.db import connect
from test_analysis_materials import (ABSTRACT, TITLE, html_article, paper, pdf_document, response, settings)

LANDING = 'https://www.usenix.org/conference/osdi25/presentation/fixture'
PDF = 'https://www.usenix.org/system/files/osdi25-fixture.pdf'


@pytest.fixture
def usenix_paper(settings, paper):
    value = deepcopy(paper)
    value.update(id='usenix-osdi25-fixture', source='USENIX OSDI 2025', source_url=LANDING,
                 url=LANDING, arxiv_id='', source_version='osdi25-fixture', pdf_url='')
    with connect(settings.database_path) as db:
        db.execute('INSERT INTO papers VALUES(?,?)', (value['id'], json.dumps(value)))
    return value


def landing(*, meta=None, links=()):
    tag = f'<meta name="citation_pdf_url" content="{meta}">' if meta else ''
    return ('<html><head>' + tag + '</head><body>' +
            ''.join(f'<a href="{url}">PDF</a>' for url in links) + '</body></html>').encode()


def cache_row(settings, value):
    return materials._cache_row(settings.database_path, value)[2]


def test_registered_landing_is_narrow_and_pure():
    assert usenix_fulltext.registered_landing(LANDING)
    for url in (LANDING.replace('https:', 'http:'), LANDING + '?redirect=1', LANDING + '#paper',
                LANDING.replace('www.usenix.org', '127.0.0.1'), LANDING.replace('/osdi25/', '/unknown25/'),
                'https://www.usenix.org/unregistered/path'):
        assert not usenix_fulltext.registered_landing(url)
        with pytest.raises(materials.MaterialError, match='unsafe_url'):
            materials.safe_url(url, 'html')


def test_citation_pdf_metadata_precedes_exact_link_fallback():
    explicit = 'https://www.usenix.org/system/files/osdi25-fixture-revised.pdf'
    assert usenix_fulltext.pdf_from_html(landing(meta=explicit, links=[PDF]), LANDING) == explicit
    assert usenix_fulltext.pdf_from_html(landing(links=['/system/files/osdi25-fixture.pdf']), LANDING) == PDF


@pytest.mark.parametrize('extra', [
    'https://example.org/system/files/osdi25-fixture.pdf',
    '/system/files/osdi25-fixture-slides.pdf', '/system/files/osdi25-slides-fixture.pdf',
    '/system/files/osdi24-fixture.pdf', '/system/files/osdi25-other-author.pdf',
    'http://127.0.0.1/system/files/osdi25-fixture.pdf',
])
def test_slides_other_editions_external_and_guessed_links_are_not_followed(extra):
    assert usenix_fulltext.pdf_from_html(landing(links=[extra, PDF]), LANDING) == PDF
    with pytest.raises(usenix_fulltext.ResolutionError, match='usenix_pdf_not_found'):
        usenix_fulltext.pdf_from_html(landing(links=[extra]), LANDING)


def test_ambiguous_official_paper_links_are_not_guessed():
    alternatives = [PDF, 'https://www.usenix.org/system/files/osdi25-paper-fixture.pdf']
    with pytest.raises(usenix_fulltext.ResolutionError, match='ambiguous_full_text_link'):
        usenix_fulltext.pdf_from_html(landing(links=alternatives), LANDING)
    meta = b'<meta name="citation_pdf_url" content="' + alternatives[0].encode() + b'">'
    meta += b'<meta name="citation_pdf_url" content="' + alternatives[1].encode() + b'">'
    with pytest.raises(usenix_fulltext.ResolutionError, match='ambiguous_full_text_link'):
        usenix_fulltext.pdf_from_html(meta, LANDING)


def test_prepare_resolves_official_landing_and_still_checks_complete_pdf_identity(settings, usenix_paper):
    calls = []
    def fetch(base, url, kind):
        calls.append((url, kind))
        return response(landing(meta=PDF), 'html', url) if kind == 'html' else response(pdf_document(), 'pdf', url)
    value = materials.prepare(settings, usenix_paper, fetch_transport=fetch)
    assert value['scope'] == 'full_text' and value['metadata']['source_url'] == PDF
    assert value['metadata']['format'] == 'pdf' and len(''.join(block['text'] for block in value['blocks'])) > 1800
    assert calls == [(LANDING, 'html'), (PDF, 'pdf')]
    assert usenix_paper['pdf_url'] == ''  # Resolver does not rewrite source bibliography.
    before = cache_row(settings, usenix_paper)
    again = materials.prepare(settings, usenix_paper, fetch_transport=lambda *_: pytest.fail('Cached read downloaded again'))
    assert again == value and cache_row(settings, usenix_paper) == before


@pytest.mark.parametrize('denied_kind', ['html', 'pdf'])
def test_access_denied_is_cached_without_bypass_or_unregistered_fallback(settings, usenix_paper, denied_kind):
    calls = []
    def fetch(base, url, kind):
        calls.append((url, kind))
        if kind == denied_kind:
            raise HTTPError(url, 403, 'Synthetic denial', {}, None)
        return response(landing(meta=PDF), 'html', url)
    result = materials.prepare(settings, usenix_paper, fetch_transport=fetch)
    assert result['scope'] == 'abstract' and result['metadata']['fallback_reason'] == 'access_denied'
    assert calls == ([(LANDING, 'html')] if denied_kind == 'html' else [(LANDING, 'html'), (PDF, 'pdf')])
    assert not materials.preparation_due(settings, usenix_paper)
    materials.prepare(settings, usenix_paper, fetch_transport=lambda *_: pytest.fail('Denial cooldown bypassed'))


def test_legacy_no_link_receives_one_new_resolver_attempt_then_normal_cooldown(settings, usenix_paper):
    materials.initialize(settings.database_path)
    canonical, fingerprint, _, key = materials._cache_row(settings.database_path, usenix_paper)
    with connect(settings.database_path) as db:
        db.execute('INSERT INTO paper_fulltexts VALUES(?,?,?,?,?,?,?,?)',
            (key, canonical, fingerprint, materials.PARSER_VERSION, None, 'no_full_text_link', materials.stamp(), time.time() + 3600))
    assert materials.preparation_due(settings, usenix_paper)
    calls = []
    def fetch(base, url, kind):
        calls.append(url)
        return response(landing(links=['/system/files/osdi25-fixture-slides.pdf']), 'html', url)
    result = materials.prepare(settings, usenix_paper, fetch_transport=fetch)
    assert result['metadata']['fallback_reason'] == 'usenix_pdf_not_found' and result['scope'] == 'abstract'
    assert calls == [LANDING] and not materials.preparation_due(settings, usenix_paper)
    assert cache_row(settings, usenix_paper)['cache_key'] == key
    materials.prepare(settings, usenix_paper, fetch_transport=lambda *_: pytest.fail('Resolver repeated before cooldown'))


def test_get_and_due_checks_never_resolve_or_write(settings, usenix_paper, monkeypatch):
    materials.initialize(settings.database_path)
    monkeypatch.setattr(materials, 'fetch_transport', lambda *_: pytest.fail('Read performed HTTP'))
    assert materials.select(settings, usenix_paper)['scope'] == 'abstract'
    assert materials.preparation_due(settings, usenix_paper)
    assert cache_row(settings, usenix_paper) is None


def test_frozen_abstract_landing_can_supply_new_page_images_without_replacing_its_text(settings, usenix_paper):
    frozen_paper = {key: usenix_paper[key] for key in ('id', 'title', 'authors', 'source_version')}
    material = {'scope': 'abstract', 'blocks': [{'id': 'original', 'text': ABSTRACT}],
                'metadata': {'format': 'abstract', 'source_url': LANDING}}
    original = deepcopy(material)
    calls = []
    def fetch(base, url, kind):
        calls.append((url, kind))
        return response(landing(meta=PDF), 'html', url)
    assert materials.background_targets(settings, frozen_paper, material=material, fetch_transport=fetch) == [('pdf', PDF)]
    assert calls == [(LANDING, 'html')] and material == original


@pytest.mark.parametrize('pdf', [pdf_document(pages=['', '']), pdf_document(title='Entirely Different Unrelated Biomedical Study')])
def test_scanned_or_wrong_identity_pdf_does_not_become_full_text(settings, usenix_paper, pdf):
    def fetch(base, url, kind):
        return response(landing(meta=PDF), 'html', url) if kind == 'html' else response(pdf, 'pdf', url)
    result = materials.prepare(settings, usenix_paper, fetch_transport=fetch)
    assert result['scope'] == 'abstract' and result['metadata']['fallback_reason'] in {'scanned_pdf', 'identity_mismatch'}


def test_existing_arxiv_success_keeps_its_fingerprint_and_cached_material(settings, paper):
    result = materials.prepare(settings, paper, fetch_transport=lambda base, url, kind: response(html_article(), 'html', url))
    assert result['scope'] == 'full_text'
    before, key = cache_row(settings, paper), materials._cache_row(settings.database_path, paper)[3]
    assert not materials.preparation_due(settings, paper)
    assert materials.prepare(settings, paper, fetch_transport=lambda *_: pytest.fail('Existing arXiv success invalidated')) == result
    assert cache_row(settings, paper) == before and materials._cache_row(settings.database_path, paper)[3] == key
