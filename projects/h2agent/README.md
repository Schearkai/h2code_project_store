# h2agent

> 作者 / Author：Schear.kai <Schear.kai@gmail.com>；许可：Apache-2.0（[LICENSE](LICENSE)、[NOTICE](NOTICE)、[OPEN_SOURCE.md](OPEN_SOURCE.md)）；版本 **0.17.3**。

h2agent 是 h2code 框架内的官方智能体项目：将 DeepSeek Harness（DSH）的智能体能力接入 h2code，提供自有 Web 界面、会话与工作区、多用户权限、插件、自动化与长任务能力。

> **发布包说明**：本包为 h2agent 项目发布包（原 h2code 框架内项目目录）。文档中本项目路径统一以 `./` 为基准；`h2code/`、`project/sys/`、`tests/` 等为 h2code 框架内路径。本包不包含 tests/、框架代码、官网后台与官方插件市场源码；官方插件由官网插件市场分发。

## 功能概览

- **对话与模式**：standard / chat / ptc / minimal / cordis 等模式；工具调用、思考过程、子代理时间线；Markdown、代码高亮与本地文件预览；会话归档/恢复/删除、重命名、导出。
- **用户与工作区**：复用 sys 账号与登录；user / developer / admin / system 角色隔离；每用户工作区、会话与密钥相互隔离。
- **模型配置**：每用户在「设置」中配置 provider、Base URL、API Key、模型与推理；密钥只写不读（0600 存储，接口仅返回掩码）。
- **审批与安全**：read-only / workspace-write / danger-full-access / auto 安全级别；h2agent-guard 对核心/私有/危险操作审批或拒绝；命令与路径守卫；操作审计。
- **插件**：内置 h2agent-guard、h2code-dev、browser-control、h2agent-cot-translation；可选官方插件 h2agent-learning、h2agent-whale、browser-use、computer-use 由官网插件市场安装；支持插件启停、MCP/Skill/模型/API 配置与兼容性检查。
- **自动化与长任务**：定时自动化任务、无人值守审批策略、运行记录与报告；长任务持久等待/唤醒、检查点、预算、人工确认与恢复；详见 [docs/LONG_RUN.md](docs/LONG_RUN.md)。
- **其他**：用量统计、插件页、系统健康检查、手机端适配、亮/暗主题。

## 运行方式

h2agent 作为 h2code 项目运行，需要 h2code 框架（[h2code_project](https://github.com/Schearkai/h2code_project)）：

1. 准备 h2code 框架与 **系统 Python 3.14.x（仅支持 3.14；3.15+ 暂不支持）**（Windows 使用 Python 3.14 x64，可用 `py -3.14`）。安装依赖用框架根 `python3 install.py h2agent`（依赖定义见 `requirements.txt`；开发/测试工具见 `install.py --dev`）。
2. 将本包放到框架的 `project/h2agent/`（或解压成品 zip 到 `project/`）。
3. 在框架根执行 `python3 init.py` 启动 runtime；h2agent 默认监听 `0.0.0.0:5890`，浏览器打开 `http://127.0.0.1:5890/`（可用 `H2CODE_H2AGENT_HOST` / `H2CODE_H2AGENT_PORT` 覆盖）。
4. 首次启动自动创建 `.h2/` 与项目 `data/`（会话、工作区、上传、SQLite 等）；用 sys 账号登录，在「设置」填写模型与 API Key 后开始对话。

- 运行环境、跨平台与排障见 [docs/h2agent-intro.md](docs/h2agent-intro.md)。
- 生产部署请自行配置 HTTPS/反向代理与强密码；**不要**把 `.h2/`、`data/`、`models/`、日志或密钥提交到仓库。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/h2agent-intro.md](docs/h2agent-intro.md) | 项目介绍、模块目录、模式与权限、隐私、排障与限制 |
| [docs/API.md](docs/API.md) | 每用户 API、会话、模型、错误码与插件 API |
| [docs/plugin-development.md](docs/plugin-development.md) | 插件与页面开发规范 |
| [docs/LEARNING.md](docs/LEARNING.md) | 统一学习插件（记忆/技能学习）与配置 |
| [docs/LONG_RUN.md](docs/LONG_RUN.md) | 长任务运行时、等待/预算/检查点/确认/恢复 |

## 目录与数据

- 入口与配置：`config.json`、`h2agent.py`、`requirements.txt`；插件目录 `plugins/`（内置）、`dsh/`（DSH 侧 guard/rm 等）、`admin/`、`http/`、`bin/`、`host/` 等。
- 运行数据：`.h2/`（会话、工作区、插件 profile、上传、`llm.json` 等）与 `data/`；首次运行自动创建，不随发布包提供，也不应提交。
- 成品包：`dist/h2agent-0.17.3.zip`（在项目仓库中提供）。

## 权限与安全要点

- 非 system 用户仅能访问自己的工作区；system 可管理全局配置与插件；核心文件、私有数据与危险命令受 guard 审批/拒绝保护。
- 密钥不回显、不写日志；接口只返回掩码或是否已配置。

## 开发与测试

- 开发流程、测试与发布材料见 h2code 框架仓库（本包不含 tests/，维护材料 `docs/UPDATE_GUIDE.md` 不随公开包发布）。
- 历史开发记录与归档文档仅保存在维护仓库（不随本包发布）。

## 许可

Apache License 2.0；第三方组件与许可见 [OPEN_SOURCE.md](OPEN_SOURCE.md)、[NOTICE](NOTICE) 与 [THIRD_PARTY_LICENSES/](THIRD_PARTY_LICENSES/)。
