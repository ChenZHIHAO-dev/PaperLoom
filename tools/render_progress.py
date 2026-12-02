"""Render the two human-readable views of the shared progress source."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "progress.json"
LANGUAGES = ("zh-CN", "en")
STATUS = {
    "zh-CN": {"done": "已实现", "partial": "部分实现", "todo": "待开发", "in_progress": "进行中", "blocked": "待解除阻塞", "completed": "已完成"},
    "en": {"done": "Implemented", "partial": "Partial", "todo": "Pending", "in_progress": "In progress", "blocked": "Blocked", "completed": "Completed"},
}


def cell(value: object) -> str:
    """Keep source text inside one Markdown table cell."""
    return str(value).replace("|", "\\|").replace("\n", " ")


def validate(data: dict) -> None:
    if data.get("schema_version") != 1:
        raise ValueError("Unsupported progress schema_version")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["updated_at"]):
        raise ValueError("updated_at must be YYYY-MM-DD")
    ids = [item["id"] for item in data["requirements"]]
    if len(ids) != 36 or set(ids) != {f"FR-{index:02}" for index in range(1, 37)}:
        raise ValueError("Requirements must contain FR-01 through FR-36 once")
    for collection in ("capabilities", "requirements", "work_items", "milestones"):
        seen = set()
        for item in data[collection]:
            if item["id"] in seen:
                raise ValueError(f"Duplicate {collection} id: {item['id']}")
            seen.add(item["id"])
            if item["status"] not in STATUS["en"]:
                raise ValueError(f"Unknown status: {item['status']}")
            for key in ("title", "scope", "deliverable", "acceptance", "changes"):
                if key in item and any(not item[key].get(language) for language in LANGUAGES):
                    raise ValueError(f"Missing translation for {item['id']}.{key}")
    if data["current_milestone"] not in {item["id"] for item in data["milestones"]}:
        raise ValueError("current_milestone must refer to an existing entry")
    if any(item["source_ref"] == "main" and item["id"] != data["current_milestone"] for item in data["milestones"]):
        raise ValueError("Only the current milestone may use main; pin older milestones to a published commit")


def render(data: dict, language: str) -> str:
    zh = language == "zh-CN"
    label = STATUS[language]
    lines = [
        "# 开发进度与版本记录" if zh else "# Development progress and milestone history",
        "",
        "[中文](../zh-CN/progress.md) | [English](../en/progress.md)",
        "",
        "> 自动生成自 [progress.json](../progress.json)。更新该文件后执行 `python tools/render_progress.py`，不要直接改本页。" if zh else "> Generated from [progress.json](../progress.json). Edit that source and run `python tools/render_progress.py`; do not edit this page directly.",
        "",
        f"更新日期：{data['updated_at']}。当前交接里程碑：`{data['current_milestone']}`；运行时版本：`{data['runtime_version']}`。" if zh else f"Updated: {data['updated_at']}. Current milestone: `{data['current_milestone']}`; runtime version: `{data['runtime_version']}`.",
        "",
        "下方版本条目是交接里程碑，未声明创建了同名 Git tag。完整记录以提交引用和 Git 历史核对。" if zh else "The entries below are handoff milestones, not claims that matching Git tags exist. Check source references against Git history.",
        "",
        "## 当前完成范围" if zh else "## Current implementation scope",
        "",
    ]
    for item in data["capabilities"]:
        check = "x" if item["status"] == "done" else " "
        lines.append(f"- [{check}] **{item['title'][language]}** — {label[item['status']]}。{item['scope'][language]}" if zh else f"- [{check}] **{item['title'][language]}** — {label[item['status']]}. {item['scope'][language]}")
    lines += ["", "## 下一步协作任务" if zh else "## Next shared work items", "", "任务拆解与接口讨论见 [技术计划](technical-plan.md)；分工建议见 [交接说明](handoff.md)。" if zh else "See the [technical plan](technical-plan.md) for the breakdown and interfaces, and [handoff](handoff.md) for suggested ownership.", ""]
    for item in data["work_items"]:
        check = "x" if item["status"] == "done" else " "
        assignee = item.get("assignee") or ("未认领" if zh else "Unassigned")
        lines += [f"### {item['id']} · {item['title'][language]}", "", f"- [{check}] {label[item['status']]} · {assignee}", f"- FR: {', '.join(item['fr_ids'])}", f"- {'交付' if zh else 'Deliverable'}: {item['deliverable'][language]}", f"- {'验收' if zh else 'Acceptance'}: {item['acceptance'][language]}", ""]
    lines += ["## 需求状态" if zh else "## Requirement status", "", "[需求表](requirements.md)定义目标；本节统一记录当前状态。勾选仅表示表中所写范围完成，不计算整个项目的百分比。" if zh else "[Requirements](requirements.md) defines the targets; this section owns the current status. A check applies only to the stated scope, not a project-wide percentage.", "", "| ID | 完成 | 功能 | 状态与当前范围 |" if zh else "| ID | Done | Capability | Status and current scope |", "| --- | --- | --- | --- |"]
    for item in data["requirements"]:
        check = "☑" if item["status"] == "done" else "☐"
        lines.append(f"| {item['id']} | {check} | {cell(item['title'][language])} | **{label[item['status']]}**: {cell(item['scope'][language])} |")
    lines += ["", "## 版本与交接记录" if zh else "## Milestone and handoff history", ""]
    for item in reversed(data["milestones"]):
        lines += [f"### {item['id']} · {item['title'][language]}", "", f"{item['date']} · {label[item['status']]} · {'贡献者' if zh else 'Contributors'}: {', '.join(item['contributors'])} · {'源码引用' if zh else 'Source ref'}: `{item['source_ref']}`", ""]
        lines += [f"- {change}" for change in item["changes"][language]]
        lines.append("")
    lines += ["## 更新约定" if zh else "## Update convention", "", "1. 开始任务时填写认领人、状态与文件范围，并先同步协作者。\n2. 完成后在本文件的数据源中记录结果和验证；每次交接/发布增加一个里程碑。新增下一条时，先把上一条的 `main` 固定为已发布提交；只有当前条目可以跟随 `main`。\n3. 运行生成器并执行 `python tools/render_progress.py --check`；代码、两语言文档和进度同一提交。" if zh else "1. Claim a work item, set its status and file ownership, and coordinate before editing.\n2. Record outcomes/checks and add a milestone for each handoff/release. Before adding the next entry, pin the previous `main` reference to its published commit; only the current entry may follow `main`.\n3. Generate both views and run `python tools/render_progress.py --check`; commit code, both language documents and progress together.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report stale output without writing")
    args = parser.parse_args()
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    validate(data)
    stale = []
    for language in LANGUAGES:
        destination = ROOT / "docs" / language / "progress.md"
        expected = render(data, language)
        actual = destination.read_text(encoding="utf-8") if destination.exists() else None
        if actual != expected:
            stale.append(destination.relative_to(ROOT).as_posix())
            if not args.check:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(expected, encoding="utf-8", newline="\n")
    if args.check and stale:
        print("Stale progress views: " + ", ".join(stale))
        return 1
    print("Progress views are synchronized." if args.check else "Rendered both progress views.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
