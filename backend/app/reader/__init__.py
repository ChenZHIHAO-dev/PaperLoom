"""站内原文阅读和个人阅读状态。"""

from . import documents, state


def initialize(path):
    documents.initialize(path)
    state.initialize(path)
