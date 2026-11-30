# 海洋知识 RAG 原型

双击 `backend/rag/start-rag-web.command` 启动[本地浏览器调试台](http://127.0.0.1:8765/)，也可在项目根目录运行 `.venv/bin/python -m backend.rag.web`。页面可选择评测样例、限定产品、仅检索或生成回答，并查看原文、引用及原始 JSON。用启动窗口的 `Ctrl+C` 停止服务。

macOS 上双击 `backend/rag/start-rag.command` 可打开终端问答窗口。输入问题后按回车，输入 `exit` 或按 `Ctrl+D` 退出。

独立 CLI 复用项目根目录的 Python 3.11 虚拟环境 `.venv`，使用 SQLite FTS5 与 pdfplumber。默认索引位于 `data/rag/knowledge.sqlite3`。以下命令从项目根目录运行。

```bash
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m backend.rag.ocean_rag ingest
.venv/bin/python -m backend.rag.ocean_rag search 'GLORYS12V1 手册中 so 的单位是什么？' --product GLORYS12V1
.venv/bin/python -m backend.rag.ocean_rag ask 'GLORYS12V1 手册中 so 的单位是什么？' --product GLORYS12V1
```

`ingest` 按 [sources.json](sources.json) 建立索引。原件保存在 `data/rag/originals/`，以 SHA-256 标识。SQLite 在一个事务中切换当前索引，旧证据 ID 仍可查到对应的旧版原件。`ingest --refresh` 重新下载并校验来源。`--db` 可在子命令之前指定另一数据库。

`search` 返回最多五条证据。PUM 变量和 CF 标准名使用精确查询，段落使用 FTS5/BM25 和中英术语映射。PUM 1.7 变量表覆盖 PDF 第 10、11 页，`sithick` 的两处原文位置均保留。导入结果的 `review` 列出需要复核的表格内容。

`ask` 用模板回答已核验的字段，其他资料解释使用百炼北京端点的 `qwen3.5-35b-a3b`。优先读取 `DASHSCOPE_API_KEY`，也支持 `config/dashscope-api-key`。回答的引用链接到证据卡，卡片包含命中原因和支持结论的原文。PDF 支持按页定位和下载，CF 支持查看原始 XML 条目和下载整份文件。仅有资料手册时，实际文件属性需要用户提供。

```bash
.venv/bin/python -m backend.rag.verify_originals
.venv/bin/python -m backend.rag.evaluate
.venv/bin/python -m backend.rag.evaluate --live
```

第一条验证原件定位、版本切换、旧引用和下载。后两条使用 20 道既有题和 12 道保留题。`--live` 对需要解释的题调用 Qwen。完整评测输出含逐题答案和引用，人工复核结论是否被原文支持。
