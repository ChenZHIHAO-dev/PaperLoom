"""Document extraction/history/accounting acceptance: synthetic files, offline models, temporary DBs."""
import hashlib
import io
import json
import logging
import struct
import zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from xml.sax.saxutils import escape

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf._page import PageObject
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.chat import documents, service
from app.db import connect
from test_analysis_management import PAPER_ID, config, dump, harness, setup_user, usage
from test_chat import BASE, body, cancel, chat, conversation, create, finish, payload_text, post_turn, set_material, turn
from test_chat_accounting import ledgers
from test_vision import upload as image_upload

DOCUMENTS = BASE + '/documents'
PRIVATE_TEXT = 'PRIVATE-DOCUMENT-CONTENT-MUST-NOT-LEAK-TO-METADATA-OR-OTHER-OWNER'


def pdf_bytes(*texts, encrypted=False):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=300, height=200)
        if text:
            font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                                     NameObject('/BaseFont'): NameObject('/Helvetica')})
            page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
            stream = DecodedStreamObject()
            stream.set_data(b'BT /F1 12 Tf 20 100 Td (' + text.encode('ascii') + b') Tj ET')
            page[NameObject('/Contents')] = writer._add_object(stream)
    if encrypted:
        writer.encrypt('fixture-private-password')
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def docx_bytes(text='Complete DOCX body', *, extras=None, document=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>')
        archive.writestr('word/document.xml', document if document is not None else
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:r><w:t>' + escape(text) + '</w:t></w:r></w:p></w:body></w:document>')
        for name, value in (extras or {}).items():
            archive.writestr(name, value)
    return output.getvalue()


def upload(chat, user='alice', *, raw=None, filename='合成附件.txt', mime='text/plain'):
    response = chat.clients[user].post(DOCUMENTS, content=PRIVATE_TEXT.encode() if raw is None else raw,
        headers={'Content-Type': mime, 'X-Filename': quote(filename, safe='')})
    assert response.status_code == 201, response.text
    return response.json()


def send(chat, identifier, document_ids, *, user='alice', content='说明上传文档。', image_ids=None, **changes):
    value = body(chat, user, content=content, **changes) | {'document_ids': document_ids}
    if image_ids is not None:
        value['image_ids'] = image_ids
    response = chat.clients[user].post(f'{BASE}/conversations/{identifier}/turns', json=value)
    assert response.status_code == 202, response.text
    return response.json(), value


def detail(chat, document, user='alice'):
    return chat.clients[user].get(DOCUMENTS + '/' + document['id'])


@pytest.mark.parametrize(('filename', 'mime', 'text'), [
    ('中文.txt', 'text/plain; charset=utf-8', '\ufeff完整中文正文\n  second line\r\nEND'),
    ('paper.MD', 'text/plain', '# Complete markdown\n\n$x^2$\nEND'),
    ('generic.md', 'application/octet-stream', 'UTF-8 Markdown body'),
])
def test_utf8_text_and_markdown_are_complete_and_model_free(chat, filename, mime, text):
    document = upload(chat, raw=text.encode('utf-8'), filename=filename, mime=mime)
    expected = text.removeprefix('\ufeff')
    assert set(document) == set(documents.METADATA)
    assert document['filename'] == filename and document['byte_size'] == len(text.encode('utf-8'))
    assert document['characters'] == len(expected) and document['pages'] is None
    preview = detail(chat, document)
    assert preview.status_code == 200 and preview.json() == document | {'text': expected}
    assert 'no-store' in preview.headers['cache-control']
    assert not chat.chat_calls and not chat.chat_prepares and not chat.calls
    assert config(chat)['budget']['used'] == 0
    with connect(chat.settings.database_path) as db:
        saved = db.execute('SELECT * FROM chat_documents WHERE id=?', (document['id'],)).fetchone()
        assert saved['data'] == text.encode('utf-8') and saved['text'] == expected
        assert saved['sha256'] == hashlib.sha256(saved['data']).hexdigest()
    before = dump(chat.settings.database_path)
    assert detail(chat, document).json()['text'] == expected
    assert dump(chat.settings.database_path) == before


def test_pdf_keeps_all_readable_pages_as_text_and_never_creates_images(chat):
    raw = pdf_bytes('FIRST-PAGE-COMPLETE', 'LAST-PAGE-COMPLETE')
    document = upload(chat, raw=raw, filename='paper.pdf', mime='application/pdf')
    value = detail(chat, document).json()
    assert document['mime'] == 'application/pdf' and document['pages'] == 2
    assert 'FIRST-PAGE-COMPLETE' in value['text'] and 'LAST-PAGE-COMPLETE' in value['text']
    assert document['characters'] == len(value['text'])
    with connect(chat.settings.database_path) as db:
        assert db.execute('SELECT COUNT(*) FROM vision_assets').fetchone()[0] == 0
    assert not chat.chat_calls


def test_docx_includes_body_tables_and_auxiliary_text_without_fetching_links(chat):
    ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    document_xml = f'<w:document xmlns:w="{ns}"><w:body><w:p><w:r><w:t>中文正文-BEGIN</w:t></w:r></w:p>'
    document_xml += '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>TABLE-CELL</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
    document_xml += '<w:p><w:hyperlink><w:r><w:t>LINK-LABEL-END</w:t></w:r></w:hyperlink></w:p></w:body></w:document>'
    extras = {'word/header1.xml': f'<w:hdr xmlns:w="{ns}"><w:p><w:r><w:t>HEADER-TEXT</w:t></w:r></w:p></w:hdr>',
              'word/footnotes.xml': f'<w:footnotes xmlns:w="{ns}"><w:footnote><w:p><w:r><w:t>FOOTNOTE</w:t></w:r></w:p></w:footnote></w:footnotes>',
              'word/_rels/document.xml.rels': '<Relationships><Relationship Target="http://169.254.169.254/private" TargetMode="External"/></Relationships>'}
    document = upload(chat, raw=docx_bytes(document=document_xml, extras=extras), filename='paper.docx', mime=documents.DOCX_MIME)
    text = detail(chat, document).json()['text']
    assert all(marker in text for marker in ('中文正文-BEGIN', 'TABLE-CELL', 'LINK-LABEL-END', 'HEADER-TEXT', 'FOOTNOTE'))
    assert '169.254' not in text and document['pages'] is None and document['characters'] == len(text)
    assert not chat.chat_calls and not chat.chat_prepares


@pytest.mark.parametrize(('raw', 'filename', 'mime', 'code'), [
    (b'', 'empty.txt', 'text/plain', 'invalid_document_upload'),
    (b' \n\t', 'empty.md', 'text/markdown', 'document_empty'),
    (b'\xff\xfe\x00\x00', 'utf16.txt', 'text/plain', 'document_unreadable'),
    (b'bad\x00body', 'binary.txt', 'text/plain', 'document_unreadable'),
    (b'%PDF-1.7\n', 'broken.pdf', 'application/pdf', 'document_unreadable'),
    (b'%PDF-1.7\n', 'disguised.txt', 'text/plain', 'document_unreadable'),
    (b'not a zip', 'broken.docx', documents.DOCX_MIME, 'document_unreadable'),
    (docx_bytes(document='<broken>'), 'broken.docx', documents.DOCX_MIME, 'document_unreadable'),
    (docx_bytes(document='<!DOCTYPE x [<!ENTITY bomb "private">]><x>&bomb;</x>'), 'dtd.docx', documents.DOCX_MIME, 'document_unreadable'),
    (b'readable', 'script.html', 'text/html', 'unsupported_document_type'),
    (b'readable', 'paper.pdf', 'text/plain', 'unsupported_document_type'),
    (b'readable', 'paper.txt', 'text/plain; charset=utf-16', 'unsupported_document_type'),
])
def test_malformed_empty_binary_and_unsupported_documents_are_rejected_without_storage(chat, raw, filename, mime, code):
    before = dump(chat.settings.database_path)
    response = chat.clients['alice'].post(DOCUMENTS, content=raw,
        headers={'Content-Type': mime, 'X-Filename': quote(filename, safe='')})
    assert response.status_code == (415 if code == 'unsupported_document_type' else 422)
    assert response.json()['detail']['code'] == code
    assert dump(chat.settings.database_path) == before and not chat.chat_calls


@pytest.mark.parametrize(('raw', 'code'), [(pdf_bytes('', encrypted=True), 'document_encrypted'), (pdf_bytes(''), 'document_empty')])
def test_encrypted_and_scanned_or_blank_pdf_are_not_promoted_to_readable_text(chat, raw, code):
    response = chat.clients['alice'].post(DOCUMENTS, content=raw,
        headers={'Content-Type': 'application/pdf', 'X-Filename': 'private.pdf'})
    assert response.status_code == 422 and response.json()['detail']['code'] == code
    assert not chat.chat_calls


def test_raw_and_extracted_character_limits_reject_instead_of_truncating(chat, monkeypatch):
    exact = '文' * documents.MAX_TEXT_CHARS
    document = upload(chat, raw=exact.encode('utf-8'))
    assert detail(chat, document).json()['text'] == exact
    for raw, code in ((b'x' * (documents.MAX_UPLOAD_BYTES + 1), 'document_too_large'),
                      ((exact + 'END').encode('utf-8'), 'document_text_too_large')):
        before = dump(chat.settings.database_path)
        response = chat.clients['alice'].post(DOCUMENTS, content=raw,
            headers={'Content-Type': 'text/plain', 'X-Filename': 'limit.txt'})
        assert response.status_code == 413 and response.json()['detail']['code'] == code
        assert dump(chat.settings.database_path) == before
    monkeypatch.setattr(documents, 'MAX_TEXT_CHARS', 8)
    for raw, name, mime in ((pdf_bytes('FULL-LONG-PDF-TEXT'), 'limit.pdf', 'application/pdf'),
                            (docx_bytes('FULL-LONG-DOCX-TEXT'), 'limit.docx', documents.DOCX_MIME)):
        with pytest.raises(HTTPException) as caught:
            documents.extract(raw, name, mime)
        assert caught.value.detail['code'] == 'document_text_too_large'


def test_docx_archive_and_xml_expansion_are_bounded_and_encryption_rejected(monkeypatch):
    raw = docx_bytes('Readable body')
    monkeypatch.setattr(documents, 'MAX_ZIP_BYTES', 8)
    with pytest.raises(HTTPException) as caught:
        documents.extract(raw, 'bounded.docx', documents.DOCX_MIME)
    assert caught.value.status_code == 413
    monkeypatch.setattr(documents, 'MAX_ZIP_BYTES', 32 * 1024 * 1024)
    monkeypatch.setattr(documents, 'MAX_XML_BYTES', 8)
    with pytest.raises(HTTPException) as caught:
        documents.extract(raw, 'bounded.docx', documents.DOCX_MIME)
    assert caught.value.status_code == 413
    monkeypatch.setattr(documents, 'MAX_XML_BYTES', 4 * 1024 * 1024)
    encrypted = bytearray(raw)
    for signature, offset in ((b'PK\x03\x04', 6), (b'PK\x01\x02', 8)):
        start = 0
        while (start := encrypted.find(signature, start)) >= 0:
            flags = struct.unpack_from('<H', encrypted, start + offset)[0]
            struct.pack_into('<H', encrypted, start + offset, flags | 1)
            start += 4
    with pytest.raises(HTTPException) as caught:
        documents.extract(bytes(encrypted), 'encrypted.docx', documents.DOCX_MIME)
    assert caught.value.detail['code'] == 'document_encrypted'


def test_nonstandard_docx_text_parts_are_included_and_embedded_bodies_are_rejected():
    raw = docx_bytes(document='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:altChunk/></w:body></w:document>')
    with pytest.raises(HTTPException) as caught:
        documents.extract(raw, 'embedded.docx', documents.DOCX_MIME)
    assert caught.value.detail['code'] == 'document_unreadable'
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types><Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/custom-header.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/></Types>')
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><w:body><w:p><w:r><w:t>BODY</w:t></w:r>'
            '<m:oMath><m:r><m:t>x=2</m:t></m:r></m:oMath></w:p></w:body></w:document>')
        archive.writestr('word/custom-header.xml', '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:p><w:r><w:t>CUSTOM-HEADER</w:t></w:r></w:p></w:hdr>')
    value = documents.extract(output.getvalue(), 'complete.docx', documents.DOCX_MIME)
    assert all(marker in value['text'] for marker in ('BODY', 'x=2', 'CUSTOM-HEADER'))


def test_status_and_document_reads_require_authentication_and_never_expose_other_owners(chat):
    document = upload(chat)
    limits = chat.clients['alice'].get(BASE + '/status').json()['limits']
    assert {key: limits[key] for key in ('documents_per_turn', 'document_bytes', 'document_chars')} == {
        'documents_per_turn': 4, 'document_bytes': 10485760, 'document_chars': 200000}
    with TestClient(chat.app) as guest:
        assert guest.post(DOCUMENTS, content=b'private').status_code == 401
        assert guest.get(DOCUMENTS + '/' + document['id']).status_code == 401
        assert guest.delete(DOCUMENTS + '/' + document['id']).status_code == 401
    for user in ('bob', 'other-admin', 'fixture-maintainer'):
        assert detail(chat, document, user).status_code == 404
        assert chat.clients[user].delete(DOCUMENTS + '/' + document['id']).status_code == 404
        setup_user(chat, user)
        own = create(chat, user)
        before = dump(chat.settings.database_path)
        rejected = chat.clients[user].post(f'{BASE}/conversations/{own["id"]}/turns',
            json=body(chat, user) | {'document_ids': [document['id']]})
        assert rejected.status_code == 404 and rejected.json()['detail']['code'] == 'document_not_found'
        assert dump(chat.settings.database_path) == before
    assert not chat.chat_calls


@pytest.mark.parametrize('ids', [[None], [42], ['missing'], ['a' * 32] * 2, ['a' * 32] * 5, 'not-a-list'])
def test_invalid_document_selection_cannot_create_or_charge_a_turn(chat, ids):
    setup_user(chat)
    own = create(chat)
    before = dump(chat.settings.database_path)
    response = chat.clients['alice'].post(f'{BASE}/conversations/{own["id"]}/turns', json=body(chat) | {'document_ids': ids})
    assert response.status_code in (404, 422)
    assert dump(chat.settings.database_path) == before and not chat.chat_calls and not chat.chat_executor.pending


def test_document_only_and_mixed_image_turns_preserve_full_history_as_untrusted_user_material(chat):
    setup_user(chat)
    first = upload(chat, raw=(PRIVATE_TEXT + '\nEND-FIRST').encode())
    second = upload(chat, raw=b'SECOND-DOCUMENT-BEGIN\nall text\nEND-SECOND', filename='second.md', mime='text/markdown')
    image = image_upload(chat)
    own = create(chat)
    sent, _ = send(chat, own['id'], [first['id']], content='')
    assert sent['turn']['documents'] == [first] and sent['turn']['images'] == []
    assert sent['conversation']['title'] == '文档问答' and not chat.chat_calls
    finish(chat)
    answer = turn(chat, own['id'], sent['turn']['id'])['assistant_text']
    send(chat, own['id'], [second['id'], first['id']], content='Follow up completely.', language='en', image_ids=[image['id']])
    finish(chat)
    messages = chat.chat_calls[-1]['messages']
    assert PRIVATE_TEXT in payload_text(messages, 'user') and PRIVATE_TEXT not in payload_text(messages, 'system')
    assert 'END-FIRST' in payload_text(messages) and 'END-SECOND' in payload_text(messages)
    assert answer in payload_text(messages, 'assistant') and 'Follow up completely.' in payload_text(messages)
    assert 'image_url' in json.dumps(messages)
    assert len(chat.chat_calls) == 2 and config(chat)['budget']['used'] == 2
    saved = conversation(chat, own['id'])
    assert saved['turns'][1]['documents'] == [second, first] and saved['title'] == '文档问答'
    assert PRIVATE_TEXT not in json.dumps(saved)
    before = dump(chat.settings.database_path)
    assert 'event: done' in chat.clients['alice'].get(f'{BASE}/conversations/{own["id"]}/events').text
    assert detail(chat, first).json()['text'].endswith('END-FIRST')
    assert conversation(chat, own['id']) == saved
    assert dump(chat.settings.database_path) == before and len(chat.chat_calls) == 2


def test_document_order_is_part_of_identity_and_empty_ids_preserve_old_intent(chat):
    setup_user(chat)
    own = create(chat)
    first, second = upload(chat), upload(chat, raw=b'SECOND')
    sent, value = send(chat, own['id'], [first['id'], second['id']])
    before = dump(chat.settings.database_path)
    retry = chat.clients['alice'].post(f'{BASE}/conversations/{own["id"]}/turns', json=value | {'expected_revision': 99999})
    assert retry.status_code == 202 and retry.json()['duplicate'] and retry.json()['turn']['id'] == sent['turn']['id']
    changed = chat.clients['alice'].post(f'{BASE}/conversations/{own["id"]}/turns', json=value | {'document_ids': [second['id'], first['id']]})
    assert changed.status_code == 409 and changed.json()['detail']['code'] == 'chat_request_conflict'
    assert dump(chat.settings.database_path) == before and len(chat.chat_executor.pending) == 1
    finish(chat)
    plain, plain_value = post_turn(chat, own['id'])
    retry_plain = chat.clients['alice'].post(f'{BASE}/conversations/{own["id"]}/turns', json=plain_value | {'document_ids': []})
    assert retry_plain.status_code == 202 and retry_plain.json()['duplicate']
    assert retry_plain.json()['turn']['id'] == plain['turn']['id'] and plain['turn']['documents'] == []
    finish(chat)
    assert len(chat.chat_calls) == 2


def test_four_documents_are_bound_once_when_the_same_submission_races(chat):
    setup_user(chat)
    own = create(chat)
    attachments = [upload(chat, raw=('COMPLETE-DOCUMENT-' + str(index)).encode()) for index in range(4)]
    value = body(chat) | {'document_ids': [document['id'] for document in attachments]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: chat.clients['alice'].post(
            f'{BASE}/conversations/{own["id"]}/turns', json=value), range(2)))
    assert all(response.status_code == 202 for response in responses)
    results = [response.json() for response in responses]
    assert sorted(result['duplicate'] for result in results) == [False, True]
    assert results[0]['turn']['id'] == results[1]['turn']['id']
    assert results[0]['turn']['documents'] == attachments
    with connect(chat.settings.database_path) as db:
        assert db.execute('SELECT COUNT(*) FROM chat_turn_documents').fetchone()[0] == 4
    finish(chat)
    assert len(chat.chat_calls) == 1 and config(chat)['budget']['used'] == 1
    assert all(('COMPLETE-DOCUMENT-' + str(index)) in payload_text(chat.chat_calls[0]['messages']) for index in range(4))


def test_document_binding_and_quota_are_atomic_even_with_concurrent_turns(chat):
    setup_user(chat, daily_requests=1)
    document = upload(chat)
    own = [create(chat), create(chat)]
    values = [(item, body(chat) | {'document_ids': [document['id']]}) for item in own]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda item: chat.clients['alice'].post(
            f'{BASE}/conversations/{item[0]["id"]}/turns', json=item[1]), values))
    assert sorted(response.status_code for response in responses) == [202, 429]
    with connect(chat.settings.database_path) as db:
        assert db.execute('SELECT COUNT(*) FROM chat_turn_documents').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM chat_turns').fetchone()[0] == 1
    assert config(chat)['budget']['reserved'] == 1 and not chat.chat_calls
    finish(chat)
    assert len(chat.chat_calls) == 1 and config(chat)['budget']['used'] == 1


def test_history_budget_counts_all_attached_documents_before_reservation(chat, monkeypatch):
    setup_user(chat)
    own = create(chat)
    document = upload(chat, raw=b'DOCUMENT-MATERIAL-' + b'x' * 500)
    send(chat, own['id'], [document['id']])
    finish(chat)
    before = dump(chat.settings.database_path)
    monkeypatch.setattr(service, 'MAX_HISTORY_CHARS', 4000)
    response = chat.clients['alice'].post(f'{BASE}/conversations/{own["id"]}/turns',
        json=body(chat, content='q' * 500) | {'document_ids': [document['id']] * 1})
    # Policy + both complete document instances exceed 4,000 characters.
    assert response.status_code == 422 and response.json()['detail']['code'] == 'chat_context_too_large'
    assert dump(chat.settings.database_path) == before and len(chat.chat_calls) == 1


def test_frozen_paper_plus_document_budget_is_rechecked_before_dispatch(chat, monkeypatch):
    setup_user(chat, read_paper_figures=False)
    set_material(chat, 'full_text', 'COMPLETE-FROZEN-PAPER-' + 'p' * 2000)
    own = create(chat, paper_id=PAPER_ID)
    document = upload(chat, raw=b'COMPLETE-UPLOAD-' + b'd' * 500)
    sent, _ = send(chat, own['id'], [document['id']])
    monkeypatch.setattr(service, 'MAX_HISTORY_CHARS', 5000)
    finish(chat)
    final = turn(chat, own['id'], sent['turn']['id'])
    assert final['status'] == 'failed' and final['error_code'] == 'chat_context_too_large'
    assert not chat.chat_calls and config(chat)['budget']['used'] == 0 and config(chat)['budget']['reserved'] == 0
    assert final['documents'] == [document]


def test_cancel_and_inactive_delete_release_content_but_keep_actual_charges_and_shared_documents(chat):
    setup_user(chat, daily_requests=3)
    document = upload(chat)
    first, second = create(chat), create(chat)
    a, _ = send(chat, first['id'], [document['id']])
    assert chat.clients['alice'].delete(DOCUMENTS + '/' + document['id']).status_code == 409
    assert chat.clients['alice'].delete(f'{BASE}/conversations/{first["id"]}').status_code == 409
    assert cancel(chat, first['id'], a['turn']['id']).status_code == 200
    assert config(chat)['budget']['used'] == 0
    send(chat, second['id'], [document['id']])
    finish(chat)
    charges, measured = ledgers(chat), usage(chat)
    assert len(chat.chat_calls) == 1
    assert chat.clients['alice'].delete(f'{BASE}/conversations/{first["id"]}').status_code == 204
    assert detail(chat, document).status_code == 200
    assert ledgers(chat) == charges and usage(chat) == measured
    assert chat.clients['alice'].delete(f'{BASE}/conversations/{second["id"]}').status_code == 204
    assert detail(chat, document).status_code == 404
    assert ledgers(chat) == charges and usage(chat) == measured and config(chat)['budget']['used'] == 1
    with connect(chat.settings.database_path) as db:
        assert db.execute('SELECT COUNT(*) FROM chat_turn_documents').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM chat_documents').fetchone()[0] == 0


def test_unused_storage_is_bounded_per_owner_and_draft_delete_makes_space(chat, monkeypatch):
    document = upload(chat, raw=b'A')
    monkeypatch.setattr(documents, 'MAX_UNUSED_DOCUMENTS', 1)
    before = dump(chat.settings.database_path)
    blocked = chat.clients['alice'].post(DOCUMENTS, content=b'B', headers={'Content-Type': 'text/plain', 'X-Filename': 'b.txt'})
    assert blocked.status_code == 413 and blocked.json()['detail']['code'] == 'document_storage_limit'
    assert dump(chat.settings.database_path) == before
    assert upload(chat, user='bob', raw=b'B')['id'] != document['id']
    assert chat.clients['alice'].delete(DOCUMENTS + '/' + document['id']).status_code == 204
    assert detail(chat, document).status_code == 404
    assert upload(chat, raw=b'B')
    monkeypatch.setattr(documents, 'MAX_USER_BYTES', 2)
    rejected = chat.clients['alice'].post(DOCUMENTS, content=b'B', headers={'Content-Type': 'text/plain', 'X-Filename': 'b.txt'})
    assert rejected.status_code == 413 and not chat.chat_calls


def test_streamed_raw_body_and_pdf_page_stream_limits_are_enforced(chat, monkeypatch):
    monkeypatch.setattr(documents, 'MAX_UPLOAD_BYTES', 32)
    before = dump(chat.settings.database_path)
    response = chat.clients['alice'].post(DOCUMENTS, content=iter([b'x' * 20, b'y' * 20]),
        headers={'Content-Type': 'text/plain', 'X-Filename': 'chunked.txt'})
    assert response.status_code == 413 and response.json()['detail']['code'] == 'document_too_large'
    assert dump(chat.settings.database_path) == before
    monkeypatch.setattr(documents, 'MAX_UPLOAD_BYTES', 10 * 1024 * 1024)
    monkeypatch.setattr(documents, 'MAX_PDF_PAGES', 1)
    with pytest.raises(HTTPException) as caught:
        documents.extract(pdf_bytes('PAGE ONE', 'PAGE TWO'), 'pages.pdf', 'application/pdf')
    assert caught.value.detail['code'] == 'document_too_large'
    monkeypatch.setattr(documents, 'MAX_PDF_PAGES', 500)
    monkeypatch.setattr(documents, 'MAX_PDF_PAGE_STREAM', 1)
    with pytest.raises(HTTPException) as caught:
        documents.extract(pdf_bytes('COMPLETE-PAGE-TEXT'), 'stream.pdf', 'application/pdf')
    assert caught.value.detail['code'] == 'document_too_large' and not chat.chat_calls


def test_pdf_parser_diagnostics_are_private_and_partial_recovery_is_rejected(monkeypatch, caplog):
    original = PageObject.extract_text

    def partial(page, *args, **kwargs):
        logging.getLogger('pypdf._page').warning('Malformed private PDF operand: %s', PRIVATE_TEXT)
        return original(page, *args, **kwargs)

    monkeypatch.setattr(PageObject, 'extract_text', partial)
    with pytest.raises(HTTPException) as caught:
        documents.extract(pdf_bytes('VALID-REMAINING-TEXT'), 'private.pdf', 'application/pdf')
    assert caught.value.detail['code'] == 'document_unreadable'
    assert PRIVATE_TEXT not in caplog.text and PRIVATE_TEXT not in str(caught.value.detail)
    logging.getLogger('pypdf._page').warning('unrelated-parser-diagnostics-still-visible')
    assert 'unrelated-parser-diagnostics-still-visible' in caplog.text
