"""Free-text conversations reuse the bounded, no-retry text transport."""
from ..analysis.provider import complete


def reply(settings, messages, *, on_delta=None):
    return complete(settings, messages, on_delta=on_delta)
