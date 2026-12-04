# 工作台启动与 API

依赖安装后，在 Finder 中双击仓库根目录的 `start-workbench.command` 即可启动并打开工作台。已在运行的工作台会直接打开。在启动窗口按 `Ctrl+C` 可停止由该窗口启动的服务。

在仓库根目录执行（macOS，Python 3.11）。已有虚拟环境时跳过第一条。

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

另开终端：

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

在浏览器打开 [工作台](http://127.0.0.1:5173/)。Vite 将 `/v1` 代理到后端，交互式 API 文档在 [FastAPI 文档](http://127.0.0.1:8000/docs)。

将 DeepSeek 密钥写入仓库根目录的 `config/deepseek-api-key`（仅一行密钥，文件权限设为 `600`）。该文件已排除 Git 跟踪。非空的 `DEEPSEEK_API_KEY` 环境变量优先。默认使用 `data/workbench/`，可通过 `PISCES_REACT_STATE` 指向其他目录。每个状态目录只运行一个后端实例。服务启动会把之前运行中的任务标记为中断。

在 React 工作台左下角打开「模型选择」，可选择 DeepSeek V4.1 Flash、Qwen 3.5 27B、Qwen 3.5 35B-A3B 或 Qwen 3.8 27B。Qwen 型号共用百炼密钥 `config/dashscope-api-key`（文件权限 `600`），也可通过 `DASHSCOPE_API_KEY` 设置。补参沿用原任务的模型。网页搜索和读取仍通过 DeepSeek API。

海洋知识库可用时，当前模型会按问题语义决定是否调用 `search_ocean_knowledge`。例如可直接问「GLORYS12V1 的产品手册里 so 的单位是什么」。从回答下方展开知识来源，可查看匹配原因、原文位置和原件。

```bash
curl -fsS http://127.0.0.1:8000/v1/knowledge/search \
  -H 'Content-Type: application/json' \
  -d '{"question":"GLORYS12V1 手册里 so 的单位是什么","product":"GLORYS12V1"}'
```

知识库初始化、独立调试和评测命令见 [RAG 管理说明](rag/README.md)。接口的证据中包含原件和预览地址。缺少索引时知识检索返回 HTTP 503，工作台依然可处理普通任务。

在仓库根目录运行 `.venv/bin/python -m backend.create_sample`，生成 `data/datasets/pisces-demo.nc`。在工作台上传该合成样例，或在任务中引用相对仓库根目录的路径，也可以给出本地绝对路径。可以用样例比较经度 10° 与 12° 的两个子区，并生成报告。

会话数据库、上传文件和报告默认保存在 `data/workbench/`。停止服务后，在仓库根目录执行维护命令。`--state` 可指定另一个数据目录。

```sh
.venv/bin/python -m backend.state_maintenance clean
.venv/bin/python -m backend.state_maintenance backup /path/to/new-backup
.venv/bin/python -m backend.state_maintenance --state /path/to/new-state restore /path/to/new-backup
```

`clean` 显示孤立文件数量和大小，加 `--apply` 后才回收空间。备份校验数据库和已引用文件，恢复目标使用新目录。原路径引用的文件与知识库索引需要另行备份。

在仓库根目录运行 `.venv/bin/python -m backend.install_basemap`，安装固定版本的 Natural Earth 1:10m 陆地底图。数据及 SHA-256 清单保存在 `data/maps/`。内置地图离线读取底图。自写沙箱脚本先画格点，再调用 `draw_basemap(ax)`。画轨迹时可先用 `draw_basemap(ax, west=160, east=210, south=10, north=55)` 设置经纬度视窗，再用 `plot_map_track(ax, longitude, latitude)` 按输入顺序连线。缺少底图时，图上会标注「未加载海岸线」。[Natural Earth 数据](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-land/)

工作台「上传数据」支持 CSV、JSON、NetCDF（.nc、.nc4）、NPY 和 NPZ。每个任务最多 10 份，合计最多 600 MiB，二进制文件单份最多 256 MiB，CSV 和 JSON 合计最多 10 MiB。分析待补参时可以继续上传或放弃该轮任务。NetCDF 经纬度格点可直接用于海洋分析。NPY 和 NPZ 可检查形状、类型和键，再做统计或绘图。如果分析需要按经纬度、日期或深度定位，请附坐标和轴顺序。NPZ 解压上限为 600 MiB，NumPy 对象数组须先转换为普通数组。

网格任务先检查选定文件，再按实际变量、单位和时间执行。组合分析由工作台按依赖推进，自写 Python 的科学计算会标记为「自定义分析」，可展开运行记录复核输入、脚本和产物。

如需按知识库中的规范设置网格计算参数，导入带 `field`、`value` 字段的规范表，并在任务中明确点名采用该文档。固定阈值的规范记录还需提供与文件一致的 `variable` 和 `units`。例如，`threshold.value,18,thetao,degC` 和 `threshold.operator,>,thetao,` 可对应列 `field,value,variable,units`。如「按海温规范对 thetao 做阈值分析」会定位规范记录并保留采用的值及原文。文档仅有说明段落、记录冲突或单位无法核对时，工作台会请求补参。

「生成结论报告」会打开模式和分析来源面板，来源预选最近一轮带证据的分析。API 可在 `POST /v1/conversations/{id}/reports` 提交 `source_task_ids` 和 `report_mode`（`brief` 短摘要，`full` 完整分析）。省略模式时通过现有补参接口选择。重算时使用「更正此分析」，或在提交新任务时附上 `supersedes_task_id`。补参附带文件时使用 `/answers/uploads` 的 multipart 入口，字段为 `question_id`、`answer` 和 `files`。

接口示例（将 ID 替换为前一步返回值，任务返回后查询状态）：

```sh
curl -X POST http://127.0.0.1:8000/v1/conversations
curl -X POST http://127.0.0.1:8000/v1/conversations/CONVERSATION_ID/tasks -H 'Idempotency-Key: example-1' -F 'goal=帮我统计那条便签的字符数'
curl http://127.0.0.1:8000/v1/conversations/CONVERSATION_ID/tasks/TASK_ID
curl -X POST http://127.0.0.1:8000/v1/conversations/CONVERSATION_ID/tasks/TASK_ID/answers -H 'Content-Type: application/json' -d '{"question_id":"QUESTION_ID","answer":"short"}'
curl -o result.png http://127.0.0.1:8000/v1/conversations/CONVERSATION_ID/tasks/TASK_ID/artifacts/ARTIFACT_ID
```

同一次任务的重试必须使用同一个 `Idempotency-Key`。输出格式使用 `-F 'formats=["png"]'`，上传使用 `-F 'files=@data.csv'`。默认使用 DeepSeek。提交时可通过 `model` 选择 `qwen3.5-27b`、`qwen3.5-35b-a3b` 或 `qwen3.8-27b`，例如 `-F 'model=qwen3.8-27b'`。

运行后端回归：`.venv/bin/python -m unittest discover -s backend/tests`。构建前端：`npm --prefix frontend run build`。
