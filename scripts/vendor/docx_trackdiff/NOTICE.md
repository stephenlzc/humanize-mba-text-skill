# 第三方组件说明（NOTICE）

本目录内嵌（vendor）自上游项目 [`stephenlzc/docx-trackdiff`](https://github.com/stephenlzc/docx-trackdiff) 的 `v1.0.0` 发布版
（对应 PyPI `docx-trackdiff==1.0.0`，`pypi/src/docx_trackdiff/`）。

- 上游许可证：**MIT License**（`Copyright (c) 2026 Big Stephen`），原文见本目录 [`LICENSE`](LICENSE)。
- 本地改动：仅将原 `compare.main()` / `verify.main()` 的主体封装为可编程调用的 `compare_docx()` 与 `verify_docx()` 函数，
  保留原 `main()` CLI 入口与全部对比、7 项自检逻辑不变；补充函数内关闭 zip 文件句柄。
- 许可关系：本目录文件作为上游 MIT 组件保留原许可证与版权声明；仓库其余自编代码（如 `scripts/docx_redline.py`）
  按仓库根目录 `LICENSE` 的许可证发布。
