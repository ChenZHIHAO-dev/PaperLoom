"""创建、编辑与发布共用的字段校验及有界图片解码。"""

import base64
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from ..vision.images import ImageError, normalize_image

IMAGE_BYTES = 5 * 1024 * 1024
# 5 张 5 MiB 图片经 Base64 编码约占 33.34 MiB，另留正文与 JSON 空间。
REQUEST_BYTES = 40 * 1024 * 1024
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


def reject(code="invalid_card", status=422):
    raise HTTPException(status, detail={"code": code, "message": "Card request could not be completed."})


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tags: list[Tag] = Field(min_length=1, max_length=20)

    @field_validator("tags")
    @classmethod
    def unique_tags(cls, tags):
        if len({tag.casefold() for tag in tags}) != len(tags) or any(not tag.isprintable() for tag in tags):
            raise ValueError("invalid tags")
        return tags


class CardInput(Preferences):
    status: Literal["draft", "published", "archived"] = "draft"
    paper_id: str | None = Field(default=None, max_length=512)
    title_zh: str = Field(default="", max_length=150)
    title_en: str = Field(default="", max_length=500)
    venue: str = Field(default="", max_length=120)
    year: int | None = Field(default=None, strict=True, ge=1900, le=2100)
    tags: list[Tag] = Field(default_factory=list, max_length=5)
    url: str = Field(default="", max_length=2048)
    # 保留首行缩进及尾部换行，避免破坏 Markdown 代码块和硬换行。
    markdown: Annotated[str, StringConstraints(strip_whitespace=False, max_length=1_048_576)] = ""
    image_order: list[Annotated[str, StringConstraints(max_length=256)]] | None = Field(default=None, max_length=5)
    motivation: str = Field(default="", max_length=12_000)
    method: str = Field(default="", max_length=12_000)
    results: str = Field(default="", max_length=12_000)
    images: list[str] = Field(default_factory=list, max_length=5)
    keep_images: list[Annotated[str, StringConstraints(max_length=256)]] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def validate_card(self):
        if not (self.title_zh or self.title_en):
            raise ValueError("missing title")
        if self.status == "published" and not any((self.markdown.strip(), self.motivation, self.method, self.results)):
            raise ValueError("missing publication body")
        if self.url:
            parts = urlsplit(self.url)
            if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
                    or parts.port == 0 or re.search(r'[\s\\{}<>"]', self.url) or not self.url.isprintable()):
                raise ValueError("invalid URL")
        if any(not field.isprintable() for field in (self.title_zh, self.title_en, self.venue)):
            raise ValueError("invalid metadata")
        if len(self.keep_images) != len(set(self.keep_images)) or len(self.keep_images) + len(self.images) > 5:
            raise ValueError("invalid figure count")
        if self.image_order is not None:
            # 只允许本次保留的链接和上传项各出现一次，不接受重复、漏项或未知标识。
            expected = self.keep_images + [f"new:{i}" for i in range(len(self.images))]
            if sorted(self.image_order) != sorted(expected):
                raise ValueError("invalid figure order")
        return self


def normalize_figure(data_url):
    """只读取栅格图片，移除 EXIF 等元数据，拒绝 SVG、动图和超大图片。"""
    header, _, encoded = data_url.partition(",")
    if header not in {"data:image/jpeg;base64", "data:image/png;base64", "data:image/webp;base64"}:
        reject("invalid_card_image")
    if len(encoded) > 4 * ((IMAGE_BYTES + 2) // 3):
        reject("card_too_large", 413)
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > IMAGE_BYTES:
            reject("card_too_large", 413)
        return normalize_image(raw)
    except (ImageError, ValueError):
        reject("invalid_card_image")
