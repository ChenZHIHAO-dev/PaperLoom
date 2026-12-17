"""Private immutable document uploads and bounded, model-free text extraction."""
import hashlib
import io
import logging
import re
import sys
import uuid
import zipfile
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import PurePosixPath
from xml.etree import ElementTree

from fastapi import HTTPException

from ..db import connect

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 200000
MAX_DOCUMENTS_PER_TURN = 4
MAX_USER_BYTES = 256 * 1024 * 1024
MAX_UNUSED_BYTES = 64 * 1024 * 1024
MAX_UNUSED_DOCUMENTS = 100
MAX_PDF_PAGES = 500
MAX_PDF_PAGE_STREAM = 8 * 1024 * 1024
MAX_PDF_STREAM_BYTES = 32 * 1024 * 1024
MAX_ZIP_MEMBERS = 1000
MAX_ZIP_BYTES = 32 * 1024 * 1024
MAX_XML_BYTES = 4 * 1024 * 1024
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
MIMES = {'.pdf': 'application/pdf', '.txt': 'text/plain', '.md': 'text/markdown', '.docx': DOCX_MIME}
WORD_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MATH_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
METADATA = ('id', 'filename', 'mime', 'byte_size', 'characters', 'pages')
_PDF_DIAGNOSTICS = ContextVar('chat_private_pdf_diagnostics', default=None)


class _PrivatePDFLogs(logging.Filter):
    def filter(self, record):
        state = _PDF_DIAGNOSTICS.get()
        if state is None:
            return True
        if record.levelno >= logging.WARNING:
            state[0] = True
        return False


_PDF_LOG_FILTER = _PrivatePDFLogs()


@contextmanager
def _private_pdf_diagnostics():
    # pypdf diagnostics can interpolate uploaded operands/objects. Its loaded
    # module loggers share a permanent filter that is active only in this
    # worker context; unrelated threads retain their ordinary diagnostics.
    for name in list(sys.modules):
        if name == 'pypdf' or name.startswith('pypdf.'):
            logging.getLogger(name).addFilter(_PDF_LOG_FILTER)
    state = [False]
    token = _PDF_DIAGNOSTICS.set(state)
    try:
        yield state
    finally:
        _PDF_DIAGNOSTICS.reset(token)


def error(code, status=422):
    raise HTTPException(status, detail={'code': code, 'message': 'The document request could not be completed.'})


def initialize(path):
    with connect(path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS chat_documents (
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), filename TEXT NOT NULL,
            mime TEXT NOT NULL, byte_size INTEGER NOT NULL, characters INTEGER NOT NULL,
            pages INTEGER, sha256 TEXT NOT NULL, data BLOB NOT NULL, text TEXT NOT NULL,
            storage_bytes INTEGER NOT NULL, created_at TEXT NOT NULL
        ); CREATE INDEX IF NOT EXISTS chat_document_owner ON chat_documents(user_id,created_at);
        CREATE TABLE IF NOT EXISTS chat_turn_documents (
            turn_id TEXT NOT NULL REFERENCES chat_turns(id), document_id TEXT NOT NULL REFERENCES chat_documents(id),
            position INTEGER NOT NULL, PRIMARY KEY(turn_id,position), UNIQUE(turn_id,document_id)
        ); CREATE INDEX IF NOT EXISTS chat_document_reference ON chat_turn_documents(document_id);''')


def _filename(value):
    if (not isinstance(value, str) or len(value) > 512
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        error('invalid_document_upload')
    try:
        value.encode('utf-8')
    except UnicodeError:
        error('invalid_document_upload')
    value = re.split(r'[/\\]', value)[-1].strip()
    if not value or len(value) > 255:
        error('invalid_document_upload')
    return value


def _mime(filename, content_type):
    if not isinstance(content_type, str):
        error('unsupported_document_type', 415)
    declared = content_type.split(';', 1)[0].strip().lower()
    suffix = PurePosixPath(filename).suffix.lower()
    actual = MIMES.get(suffix)
    if actual is None:
        error('unsupported_document_type', 415)
    allowed = {'', 'application/octet-stream', actual}
    if suffix == '.md':
        allowed.add('text/plain')
    if declared not in allowed:
        error('unsupported_document_type', 415)
    charset = re.search(r'(?:^|;)\s*charset\s*=\s*[\"\']?([^;\"\'\s]+)', content_type, re.I)
    if actual.startswith('text/') and charset and charset[1].lower() not in {'utf-8', 'utf8'}:
        error('unsupported_document_type', 415)
    return actual


def _checked_text(text):
    if len(text) > MAX_TEXT_CHARS:
        error('document_text_too_large', 413)
    if not text.strip():
        error('document_empty')
    # JSON/model input must remain valid Unicode and cannot carry binary controls.
    if any((ord(char) < 32 and char not in '\n\r\t\f') or ord(char) == 127 for char in text):
        error('document_unreadable')
    try:
        text.encode('utf-8')
    except UnicodeError:
        error('document_unreadable')
    return text


def _plain(body):
    if body.startswith((b'%PDF-', b'PK\x03\x04', b'\xd0\xcf\x11\xe0')):
        error('document_unreadable')
    try:
        return body.decode('utf-8-sig')
    except UnicodeError:
        error('document_unreadable')


def _pdf(body):
    import pypdf  # Load parser modules before installing context-scoped filters.
    with _private_pdf_diagnostics() as diagnostics:
        value = _read_pdf(body)
        if diagnostics[0]:
            # A parser-recovered/partial text result must not become a complete upload.
            error('document_unreadable')
        return value


def _read_pdf(body):
    from pypdf import PdfReader
    if not body.startswith(b'%PDF-'):
        error('document_unreadable')
    try:
        reader = PdfReader(io.BytesIO(body), strict=True)
        if reader.is_encrypted:
            error('document_encrypted')
        pages = len(reader.pages)
        if pages > MAX_PDF_PAGES:
            error('document_too_large', 413)
        parts, characters, stream_bytes = [], 0, 0
        for page in reader.pages:
            stream = page.get_contents()
            size = len(stream.get_data()) if stream is not None else 0
            stream_bytes += size
            if size > MAX_PDF_PAGE_STREAM or stream_bytes > MAX_PDF_STREAM_BYTES:
                error('document_too_large', 413)
            text = page.extract_text() or ''
            characters += len(text) + (2 if parts else 0)
            if characters > MAX_TEXT_CHARS:
                error('document_text_too_large', 413)
            parts.append(text)
        return '\n\n'.join(parts), pages
    except HTTPException:
        raise
    except Exception:
        # Parser diagnostics can contain private material; expose only a safe code.
        error('document_unreadable')


def _xml(body):
    # Office's normal UTF-8 XML is sufficient here. Reject DTD/entity declarations
    # before parsing (including UTF-16/32 NUL encodings), never resolve links.
    if b'\x00' in body or re.search(br'<!\s*(?:DOCTYPE|ENTITY)', body, re.I):
        error('document_unreadable')
    return ElementTree.fromstring(body)


def _word_text(root):
    parts, characters = [], 0

    def append(text):
        nonlocal characters
        characters += len(text)
        if characters > MAX_TEXT_CHARS:
            error('document_text_too_large', 413)
        parts.append(text)

    def visit(element):
        if element.tag == WORD_NS + 'del':
            return
        if element.tag == WORD_NS + 'altChunk':
            # An embedded HTML/RTF body would otherwise silently disappear.
            error('document_unreadable')
        if element.tag in {WORD_NS + 't', MATH_NS + 't'}:
            append(element.text or '')
        elif element.tag == WORD_NS + 'tab':
            append('\t')
        elif element.tag in {WORD_NS + 'br', WORD_NS + 'cr'}:
            append('\n')
        for child in element:
            visit(child)
        if element.tag in {WORD_NS + 'p', WORD_NS + 'tr'}:
            append('\n')
        elif element.tag == WORD_NS + 'tc':
            append('\t')

    visit(root)
    return ''.join(parts)


def _docx(body):
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_MEMBERS or sum(info.file_size for info in entries) > MAX_ZIP_BYTES:
                error('document_too_large', 413)
            names = [info.filename for info in entries]
            if len(set(names)) != len(names):
                error('document_unreadable')
            for info in entries:
                if info.flag_bits & 1:
                    error('document_encrypted')
                if (info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                        or info.filename.startswith(('/', '\\')) or '\\' in info.filename
                        or '..' in PurePosixPath(info.filename).parts):
                    error('document_unreadable')

            def xml(name):
                info = archive.getinfo(name)
                if info.file_size > MAX_XML_BYTES:
                    error('document_too_large', 413)
                with archive.open(info) as stream:
                    raw = stream.read(MAX_XML_BYTES + 1)
                if len(raw) > MAX_XML_BYTES:
                    error('document_too_large', 413)
                return _xml(raw)

            types = xml('[Content_Types].xml')
            main_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
            if not any(part.get('PartName') == '/word/document.xml' and part.get('ContentType') == main_type for part in types):
                error('document_unreadable')
            main = xml('word/document.xml')
            if main.tag != WORD_NS + 'document':
                error('document_unreadable')
            body_text = _word_text(main)
            parts, characters = [body_text], len(body_text)
            # Include visible auxiliary text as well as body paragraphs/tables.
            text_types = {'application/vnd.openxmlformats-officedocument.wordprocessingml.' + kind + '+xml'
                          for kind in ('header', 'footer', 'footnotes', 'endnotes', 'comments')}
            typed_parts = {part.get('PartName', '').lstrip('/') for part in types if part.get('ContentType') in text_types}
            extra = sorted(typed_parts | {name for name in names if re.fullmatch(
                r'word/(?:header\d+|footer\d+|footnotes|endnotes|comments)\.xml', name)})
            for name in extra:
                text = _word_text(xml(name))
                characters += len(text) + 2
                if characters > MAX_TEXT_CHARS:
                    error('document_text_too_large', 413)
                parts.append(text)
            return '\n\n'.join(parts)
    except HTTPException:
        raise
    except Exception:
        error('document_unreadable')


def extract(body, filename, content_type):
    """Reject incomplete/oversized extraction; never truncate or call a model."""
    if not isinstance(body, bytes) or not body:
        error('invalid_document_upload')
    if len(body) > MAX_UPLOAD_BYTES:
        error('document_too_large', 413)
    filename = _filename(filename)
    mime = _mime(filename, content_type)
    pages = None
    if mime == 'application/pdf':
        text, pages = _pdf(body)
    elif mime == DOCX_MIME:
        text = _docx(body)
    else:
        text = _plain(body)
    text = _checked_text(text)
    return {'filename': filename, 'mime': mime, 'byte_size': len(body),
            'characters': len(text), 'pages': pages, 'text': text}


def _row(db, user_id, document_id, *, text=False):
    if not isinstance(document_id, str) or not re.fullmatch(r'[a-f0-9]{32}', document_id):
        error('document_not_found', 404)
    row = db.execute('SELECT ' + ','.join(METADATA) + (',text' if text else '') +
                     ' FROM chat_documents WHERE id=? AND user_id=?', (document_id, user_id)).fetchone()
    if row is None:
        error('document_not_found', 404)
    return dict(row)


def upload(base, user_id, body, filename, content_type):
    value = extract(body, filename, content_type)
    storage_bytes = len(body) + len(value['text'].encode('utf-8'))
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone():
            error('login_required', 401)
        used = db.execute('SELECT COALESCE(sum(storage_bytes),0) FROM chat_documents WHERE user_id=?', (user_id,)).fetchone()[0]
        unused = db.execute('''SELECT count(*),COALESCE(sum(storage_bytes),0) FROM chat_documents d
            WHERE user_id=? AND NOT EXISTS(SELECT 1 FROM chat_turn_documents t WHERE t.document_id=d.id)''', (user_id,)).fetchone()
        if (used + storage_bytes > MAX_USER_BYTES or unused[0] >= MAX_UNUSED_DOCUMENTS
                or unused[1] + storage_bytes > MAX_UNUSED_BYTES):
            error('document_storage_limit', 413)
        document_id = uuid.uuid4().hex
        db.execute('''INSERT INTO chat_documents
            (id,user_id,filename,mime,byte_size,characters,pages,sha256,data,text,storage_bytes,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
            (document_id, user_id, value['filename'], value['mime'], value['byte_size'], value['characters'], value['pages'],
             hashlib.sha256(body).hexdigest(), body, value['text'], storage_bytes, datetime.now(timezone.utc).isoformat()))
        return _row(db, user_id, document_id)


def detail(base, user_id, document_id):
    with connect(base.database_path) as db:
        return _row(db, user_id, document_id, text=True)


def delete_unused(base, user_id, document_id):
    with connect(base.database_path) as db:
        db.execute('BEGIN IMMEDIATE')
        _row(db, user_id, document_id)
        if db.execute('SELECT 1 FROM chat_turn_documents WHERE document_id=? LIMIT 1', (document_id,)).fetchone():
            error('document_in_use', 409)
        db.execute('DELETE FROM chat_documents WHERE id=? AND user_id=?', (document_id, user_id))


def selection(db, user_id, document_ids, *, text=False):
    if (not isinstance(document_ids, list) or len(document_ids) > MAX_DOCUMENTS_PER_TURN
            or any(not isinstance(value, str) for value in document_ids)
            or len(set(document_ids)) != len(document_ids)):
        error('invalid_document_selection')
    return [_row(db, user_id, document_id, text=text) for document_id in document_ids]


def bind_turn(db, user_id, turn_id, document_ids):
    # Both ownership and link insertion run within the submit/reservation writer transaction.
    values = selection(db, user_id, document_ids)
    if not db.execute('SELECT 1 FROM chat_turns WHERE id=? AND user_id=?', (turn_id, user_id)).fetchone():
        error('document_not_found', 404)
    db.executemany('INSERT INTO chat_turn_documents VALUES(?,?,?)',
                   [(turn_id, value['id'], index) for index, value in enumerate(values)])


def turn_documents(db, user_id, turn_id, *, text=False):
    if not db.execute('SELECT 1 FROM chat_turns WHERE id=? AND user_id=?', (turn_id, user_id)).fetchone():
        error('document_not_found', 404)
    return [_row(db, user_id, row['document_id'], text=text) for row in db.execute(
        'SELECT document_id FROM chat_turn_documents WHERE turn_id=? ORDER BY position', (turn_id,))]


def release_conversation(db, user_id, conversation_id):
    values = [row[0] for row in db.execute('''SELECT DISTINCT d.document_id FROM chat_turn_documents d
        JOIN chat_turns t ON t.id=d.turn_id WHERE t.conversation_id=? AND t.user_id=?''', (conversation_id, user_id))]
    db.execute('''DELETE FROM chat_turn_documents WHERE turn_id IN
        (SELECT id FROM chat_turns WHERE conversation_id=? AND user_id=?)''', (conversation_id, user_id))
    for document_id in values:
        db.execute('''DELETE FROM chat_documents WHERE id=? AND user_id=?
            AND NOT EXISTS(SELECT 1 FROM chat_turn_documents WHERE document_id=?)''', (document_id, user_id, document_id))
