# 项目文档

选择阅读语言：

- [简体中文](zh-CN/README.md)
- [English](en/README.md)

文档按语言分别维护；每个同名文件互相提供切换入口。`AGENTS.md`保留英文。

功能状态、协作任务和版本记录只有一个维护来源：[progress.json](progress.json)。两版进度由`python tools/render_progress.py`生成，提交前执行`--check`。

```text
docs/
  README.md          语言与维护入口
  progress.json      统一进度源
  zh-CN/             中文完整文档
  en/                English documentation
  assets/            两语言共用截图
```

当前生产环境的真实地址、SSH和其他项目说明只在维护者本地私发，不进入公开文档。
