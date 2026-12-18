"""Keeping parser warnings from leaking private PDF contents."""

from contextlib import contextmanager
from contextvars import ContextVar
import logging
import sys

_PDF_DIAGNOSTICS = ContextVar('private_pdf_diagnostics', default=None)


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
def private_pdf_diagnostics():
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
