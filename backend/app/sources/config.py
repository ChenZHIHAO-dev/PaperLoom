"""采集配置的公开契约；只允许登记来源和经过验证的查询参数。"""

import hashlib
import json
import re
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationInfo, field_validator, model_serializer, model_validator

from .adapters import SOURCES
from ..topics.catalog import TOPIC_LABELS, categories_for_topics, expand_topic_ids, TOPIC_RULES_VERSION, LEGACY_TOPIC_RULES_VERSION


class IngestionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    _rules_version: str = PrivateAttr(default=TOPIC_RULES_VERSION)

    sources: list[str] = Field(default_factory=lambda: ["arxiv", "usenix_osdi25"], min_length=1, max_length=20)
    mode: Literal["incremental", "backfill"] = "incremental"
    categories: list[str] = Field(default_factory=lambda: ["cs.DC", "cs.LG"], min_length=1, max_length=10)
    date_from: date | None = None
    date_to: date | None = None
    page_size: int = Field(default=50, ge=1, le=100, strict=True)
    max_pages: int = Field(default=3, ge=1, le=20, strict=True)
    # None is internal legacy mode, not a new public input. Old frozen jobs retain
    # their original per-source page budget; new forms use one global allowance.
    max_candidates: int | None = Field(default=150, ge=1, le=2000, strict=True)
    max_new_papers: int | None = Field(default=None, ge=1, le=10000, strict=True)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    exclude_keywords: list[str] = Field(default_factory=list, max_length=20)
    # 保留旧“父方向＋全部子方向”的输入上限；新配置归一化后最多14个公开方向。
    research_topics: list[str] = Field(default_factory=list, max_length=15)

    @model_validator(mode="before")
    @classmethod
    def compatible_budget(cls, value, info: ValidationInfo):
        if isinstance(value, dict):
            value = dict(value)
            if "max_candidates" in value:
                if value["max_candidates"] is None:
                    raise ValueError("max_candidates must be an integer between 1 and 2000.")
            elif ((info.context or {}).get("frozen_scope")
                  or (info.context or {}).get("stored_schedule")
                  or "page_size" in value or "max_pages" in value):
                value["max_candidates"] = None
        return value

    @model_serializer(mode="wrap")
    def public_config(self, handler):
        value = handler(self)
        if self.max_candidates is None:
            value.pop("max_candidates", None)
        return value

    @field_validator("research_topics")
    @classmethod
    def known_research_topics(cls, values, info: ValidationInfo):
        if any(value not in {*TOPIC_LABELS, "embodied"} for value in values):
            raise ValueError("Use a registered research-topic preset.")
        # 恢复冻结任务时不能用新配置规范化改变原查询／分类范围。
        return sorted(set(values)) if (info.context or {}).get("frozen_scope") else expand_topic_ids(values)

    @field_validator("sources")
    @classmethod
    def registered_sources(cls, values):
        if any(value not in SOURCES for value in values):
            raise ValueError("Only registered paper sources are allowed.")
        return sorted(set(values))

    @field_validator("categories")
    @classmethod
    def safe_categories(cls, values):
        # 防止查询运算符/URL注入；不把用户输入当成任意 arXiv 查询执行。
        if any(not re.fullmatch(r"[a-z][a-z0-9-]{0,24}(?:\.[A-Z][A-Z0-9-]{0,15})?", value) for value in values):
            raise ValueError("Use arXiv category identifiers such as cs.DC or cs.LG.")
        return sorted(set(values))

    @field_validator("keywords", "exclude_keywords")
    @classmethod
    def clean_keywords(cls, values):
        result = sorted({" ".join(value.split()).casefold() for value in values if value.strip()})
        if any(len(value) > 100 for value in result):
            raise ValueError("Each keyword must have at most 100 characters.")
        return result

    @model_validator(mode="after")
    def ordered_dates(self, info: ValidationInfo):
        if (info.context or {}).get('frozen_scope'):
            self._rules_version=(info.context or {}).get('topic_rules_version') or LEGACY_TOPIC_RULES_VERSION
        if self.research_topics and not (info.context or {}).get("frozen_scope"):
            self.categories = categories_for_topics(self.research_topics)
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to.")
        if self.date_from and self.date_from > datetime.now(timezone.utc).date():
            raise ValueError("date_from must not be in the future.")
        return self

    def key(self, scope=False):
        """任务复用绑定所有参数；增量水位不绑定单轮预算或页长。"""
        value = self.model_dump(mode="json")
        # 未配置上限的旧任务保留原哈希；总新增预算不改变增量范围和水位。
        if value['max_new_papers'] is None or scope:
            value.pop('max_new_papers')
        if not value["research_topics"]:
            value.pop("research_topics")  # 保留已有默认任务和水位的配置哈希。
        else:
            value["topic_rules_version"] = self._rules_version
        if scope:
            for key in ("sources", "page_size", "max_pages", "max_candidates"):
                value.pop(key, None)
        elif self.max_candidates is not None:
            # These compatibility fields do not control a global-budget job.
            value.pop("page_size", None)
            value.pop("max_pages", None)
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
