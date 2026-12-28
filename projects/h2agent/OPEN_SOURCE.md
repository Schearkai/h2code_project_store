# h2agent · 开源与二次改动声明 / Open-source & Derivative Works Statement

- 项目：h2code · h2agent（./）
- 作者 / Author：Schear.kai <Schear.kai@gmail.com>
- 版权 / Copyright：Copyright 2026 Schear.kai
- 许可 / License：Apache License 2.0（全文见 [LICENSE](LICENSE)）
- 声明日期：2026-12-23（后续新增/修改第三方代码、素材、模型或协议实现时，必须同步更新本文件、[NOTICE](NOTICE)、[THIRD_PARTY_LICENSES/](THIRD_PARTY_LICENSES/) 与根目录 [NOTICE ](NOTICE)；若改动在内置插件 zip 内，还必须升版本并重新打包）

## 1. 本项目自有部分

除第 2 节列出的第三方/上游内容外，h2agent 的 Python 后端（admin/、http/）、自有 UI/JS/CSS、测试与文档均为 Schear.kai 原创，采用 Apache-2.0。项目内置插件随仓库以 zip 发布（./plugins/，当前版本与许可以 index.json 及包内清单为准）；`h2agent-learning`、`h2agent-whale`、`browser-use`、`computer-use` 已迁至官网官方插件市场，以市场条目 zip 分发。每个 zip 内含 Apache-2.0 LICENSE 与包内第三方条款（如有）；browser-use 插件包含由 browser-use 1.0.12 官方 Skill 改编的 MIT 文本与 browser-use/browser-harness MIT 许可文件，computer-use 插件包含 DSH CUA 0.3.0-rc.2 原生 helper 与对应 MIT/第三方许可文件，h2agent-whale 另含 NOTICE.md，h2agent-learning 内含下文 BGE 模型。

h2agent 运行在 DeepSeek Harness（DSH）SDK/runtime 之上，采用兼容 DSH bundle（package.json + cordis.patch.yml）与 h2agent 原生插件两种格式；DSH CLI/runtime 仅为运行期依赖（见第 2 节），不随本仓库分发。独立进程子代理所需的 @deepseek-ai/dsh-sdk-client 0.3.0-rc.2 以带本地启动补丁的副本随仓库分发（vendor/dsh-sdk-client）；h2agent-subagent-guidance 为 h2agent 自有的 Apache-2.0 宿主插件。

## 2. 第三方 GitHub 开源组件 / 二次改动清单

| 组件 | 上游 GitHub / 来源 | 许可 | 本仓库位置 | 版本/来源 | 是否含二次改动 | 本地改动与说明 | 许可文件 |
|---|---|---|---|---|---|---|---|
| CodeMirror 5.65.16 | https://github.com/codemirror/codemirror5/tree/5.65.16 | MIT（Copyright (C) 2017 by Marijn Haverbeke and others） | ./http/static/vendor/h2a-codemirror/ | cdnjs codemirror@5.65.16（2026-12-19）；与 project/sys 的离线副本内容一致；21 个文件（19 个 JS/CSS：18 上游 + 本地 JSON 垫片；另 LICENSE、README） | **是（本地新增/适配，非纯原样）** | 18 个上游 JS/CSS 未改写；新增本地 JSON 模式垫片 mode/json/json.min.js（上游 5.65.16 无此文件；将 mode 名 json 别名到内置 javascript JSON 模式），供 h2agent /files 工作区文件管理页使用（admin/web/files.py）。详见 vendor README。 | vendor/h2a-codemirror/LICENSE；副本 THIRD_PARTY_LICENSES/CodeMirror-MIT.txt |
| BGE 中文向量模型 bge-small-zh-v1.5 | 模型 https://huggingface.co/BAAI/bge-small-zh-v1.5 ；代码/模型族 https://github.com/FlagOpen/FlagEmbedding ；ONNX 转换 https://huggingface.co/Xenova/bge-small-zh-v1.5 | MIT（BAAI/bge-small-zh-v1.5；ONNX 转换 Xenova；Copyright 归上游作者/贡献者） | 打包在官网官方插件市场 h2agent-learning 条目 zip（当前 project/h2code_website/data/uploads/plugins/plugin-d7dc06dd62a0.zip；原 ./plugins/h2agent-learning-0.14.1.zip 已迁出）内 models/bge-small-zh-v1.5/；安装后解压到 .h2/plugins/h2agent-learning/models/bge-small-zh-v1.5/ | 上游 revision 75c43b069aac4d136ba6bc1122f995fedcfd2781；model.onnx 94,851,877 bytes + tokenizer/config/manifest/上游 README 共 8 文件；manifest 记录每个文件 SHA-256 | **否（权重未修改；为上游 ONNX 转换产物并随插件打包）** | 未重训/未改权重；h2agent 记忆后端本地加载（不联网下载）；更新流程：tools/update_scan.py --check-model/--update-model 更新 .h2 插件模型 → 升 h2agent-learning 插件 version → tools/repackage_plugin.py h2agent-learning --allow-dsh --yes；与上游 MIT 归属随附于 zip 内 UPSTREAM_README_BAAI.md 与本目录许可文本。 | THIRD_PARTY_LICENSES/bge-small-zh-v1.5-MIT.txt；zip 内 models/bge-small-zh-v1.5/UPSTREAM_README_BAAI.md 与 manifest.json |
| DeepSeek-Balance-Whale-Widget | https://github.com/MeteorNOX/DeepSeek-Balance-Whale-Widget | MIT（Copyright (c) 2026 MeteorNOX；上游 assets/ 不适用 MIT） | 影响 ./plugins/h2agent-whale-0.12.4.zip（ui/h2a-whale.js、ui/h2a-whale.css、server/whale.py、NOTICE.md） | 上游参考实现；h2agent 为独立重写（非移植/非再分发） | **是（二次创作：思路、经典云朵轮廓与交互/计价思路的衍生；代码独立重写）** | 借鉴创意、贴右下几何布局、余额/峰谷/气泡/悬停菜单交互、按 token 峰谷计价与「经典云朵气泡轮廓」（上游 MIT 代码中的 FRAME_CLASSIC_BIG_D + 两个椭圆）；未复制上游代码、音频、动图或头像素材；角色头像鲸鱼娘.png 为用户提供素材（非上游、非 Apache-2.0 授权范围）；升级/改动时同步 zip 内 NOTICE.md、本文件与许可文本。 | THIRD_PARTY_LICENSES/DeepSeek-Balance-Whale-Widget-MIT.txt；zip 内 h2agent-whale/NOTICE.md |
| DeepSeek Harness SDK / runtime | https://github.com/deepseek-ai/deepseek-harness | MIT；runtime 另含 THIRD_PARTY_NOTICES | 运行期依赖，不随仓库/插件 zip 分发（requirements.txt deepseek-harness-sdk==0.3.0rc2；由系统 Python / DSH runtime 启动） | 0.3.0rc2 | 否（依赖，不含二次改动） | 仅作为运行时/SDK 依赖安装，其源码/二进制与第三方声明由上游包分发；h2agent 自行实现 DSH 兼容插件格式、守卫、桥接与 UI，不复用 DSH Web 前端。 | 上游包 LICENSE / THIRD_PARTY_NOTICES（未复制进仓库） |
| browser-use 1.0.12 / browser-harness 0.1.16 | https://github.com/browser-use/browser-use （release/tag 1.0.12）；https://github.com/browser-use/browser-harness | MIT（browser-use: Copyright (c) 2024 Gregor Zunic；browser-harness: Copyright (c) 2026 Browser Use） | ./plugins/browser-use-0.1.1.zip 内改编 Skill 与许可；运行时由插件私有 venv 安装 requirements.txt，不随仓库/zip 分发代码 | browser-use 1.0.12（2026-12-08，commit 6cc0b70b6d20d43d41d20fd9c30e4e4888c78feb）；browser-harness 0.1.16；Python >=3.11,<4.0 | **是（官方 Skill 改为本地-only；运行时包不改代码）** | 插件默认关闭、不要求 Browser Use Cloud/API Key；首次启用由 h2agent 在 .h2/venvs/browser-use 安装 requirements；升级流程见插件 zip 内 UPGRADING.md / UPSTREAM.json（对照 GitHub release 与迁移说明）；许可证见 zip 内 LICENSE.browser-use / LICENSE.browser-harness。 | THIRD_PARTY_LICENSES/browser-use-MIT.txt；THIRD_PARTY_LICENSES/browser-harness-MIT.txt；plugin zip LICENSE.browser-use、LICENSE.browser-harness |
| DeepSeek Harness Computer Use（dsh-cua / dsh-cua-mcp / dsh-cua-macos / dsh-cua-windows）0.3.0-rc.2 | https://github.com/deepseek-ai/deepseek-harness（packages/computer-use） | MIT | ./plugins/computer-use-0.1.1.zip（helpers/darwin-arm64、helpers/darwin-x64、helpers/win-x64，及 LICENSE.dsh-cua、LICENSE.dsh-cua-windows、LICENSE.cua-driver 等） | DSH runtime 0.3.0-rc.2 内置 cua-mcp profile；helper 取自同版本 DSH CUA npm 包（0.3.0-rc.2） | **否（helper 原样随包；外层插件代码为 h2agent Apache-2.0）** | 默认关闭、仅 system；cua_run_code 由 guard 审批；helper 须随 DSH CUA 版本同步（见包内 UPGRADING.md/UPSTREAM.json）；Windows helper 另含第三方 .NET 程序集，其上游许可需同步保留 | THIRD_PARTY_LICENSES/DeepSeek-Harness-CUA-MIT.txt、DeepSeek-Harness-CUA-Windows-MIT.txt、Cua-Driver-LICENSE.txt、computer-use-icon-LICENSE.txt、frame-forwarding-LICENSE.txt；plugin zip LICENSE.dsh-cua、LICENSE.dsh-cua-windows 等 |
| @deepseek-ai/dsh-sdk-client | https://github.com/deepseek-ai/deepseek-harness (packages/sdk/client) | MIT | ./vendor/dsh-sdk-client/（package.json、LICENSE、lib/index.js）；profile 初始化复制到 DSH profile 的 node_modules/@deepseek-ai/dsh-sdk-client | 0.3.0-rc.2（npm 包；H2agent runtime 启动补丁副本） | **是（本地启动补丁）** | lib/index.js 增加 H2AGENT_DSH_RUNTIME_LAUNCH 启动路径：优先使用 Python SDK resolve_bundled_launch_args 提供的打包/开发 runtime 参数，绕过 installedDshNodeLaunch 的 process.execPath 探测；用于 dsh-sdk 独立进程子代理。其余包文件与许可未改，详见 vendor/dsh-sdk-client/README.h2agent.md；依赖的 @deepseek-ai/dsh 与 peer 包由 DSH profile 宿主提供。 | vendor/dsh-sdk-client/LICENSE；THIRD_PARTY_LICENSES/DeepSeek-Harness-SDK-Client-MIT.txt |
| 插件市场运行期安装的第三方插件（如 dsh-ops、dsh-tool-epub 等） | 各插件上游（npm/GitHub，以市场索引为准） | 各插件自有许可 | 运行期由 system 安装到 .h2/profiles 与 .h2/plugins，不随仓库/内置 zip 分发 | 以市场版本为准 | 否（不随项目分发） | 其许可、代码与数据由插件作者负责；h2agent 仅提供安装/启停/卸载；卸载清理运行期文件。 | 各插件包内 LICENSE/NOTICE |
| 用户提供素材：鲸鱼娘头像 | 用户提供（鲸鱼娘.png，610×610 透明 PNG） | 非 Apache-2.0 / 非 MIT；由用户提供并指定用于本挂件 | 打包在 ./plugins/h2agent-whale-0.12.4.zip 的 assets/whale-girl.png（原 ./鲸鱼娘.png 已移入 zip 并从仓库删除） | 用户提供 | 否（用户素材） | 仅用于 h2agent-whale 挂件头像；不来自上游开源素材，不默认按项目 Apache-2.0 授权；再分发前请确认素材授权。 | 无（见本文件与 zip 内 NOTICE.md） |

## 3. 结论：哪些是 GitHub 开源二次改动？

- **直接修改/新增（衍生）**：CodeMirror 5.65.16（离线副本 + 本地 JSON 模式垫片，MIT）；h2agent-whale（MeteorNOX/DeepSeek-Balance-Whale-Widget 的二次创作：思路、云朵轮廓与交互/计价，MIT 归属保留，独立重写，上游素材未用）；@deepseek-ai/dsh-sdk-client 0.3.0-rc.2（MIT，本地启动补丁的 vendored 副本）；browser-use 插件的官方 Skill（MIT，改为本地-only 约束）。
- **原样打包的 GitHub 开源组件（未改权重/未改代码）**：BGE bge-small-zh-v1.5 模型（BAAI/FlagOpen，MIT；Xenova ONNX 转换）随官网官方插件市场 h2agent-learning 条目 zip 打包；CodeMirror 18 个上游 JS/CSS（MIT）。
- **运行期依赖 / 不随仓库分发**：DeepSeek Harness SDK/runtime 的 CLI/runtime（MIT；独立进程子代理的 sdk-client 见第 2 节 vendored 条目）；browser-use 插件运行期安装的 browser-use 1.0.12 / browser-harness 0.1.16（MIT）；市场安装的第三方插件；用户提供的鲸鱼娘头像。
- 除上表外，未发现其他 GitHub 开源代码、模型、素材或协议的二次改动；如后续引入，必须按第 5 节更新。

## 4. 插件 zip 与许可对应（内置 + 官网官方插件市场，以 index.json/市场条目与包内清单为准）

- ./plugins/h2agent-guard-0.12.1.zip：自有代码，Apache-2.0（zip 内 LICENSE）。
- ./plugins/h2code-dev-0.12.0.zip：h2agent 原生插件包；包内清单/代码按 LICENSE（Apache-2.0）；MCP/Skill 等条款见包内清单。
- ./plugins/browser-control-0.12.0.zip：h2agent 原生插件包；包内清单/代码按 LICENSE（Apache-2.0）；@opencode-ai/browser-control（MIT）依赖见包内清单。
- 官网官方插件市场 h2agent-learning 条目（当前 plugin-d7dc06dd62a0，0.14.1）：自有代码 Apache-2.0；含 BGE 模型（MIT，见上表与 THIRD_PARTY_LICENSES/bge-small-zh-v1.5-MIT.txt）。
- 官网官方插件市场 h2agent-whale 条目（当前 plugin-d4c2514abc3e，0.12.4）：自有代码 Apache-2.0；二次创作归属见 zip 内 NOTICE.md；含用户提供头像 assets/whale-girl.png（非 Apache-2.0）。
- 官网官方插件市场 browser-use 条目（当前 plugin-b6dd2efc3b2d，0.1.1）：集成代码/文档按 LICENSE（Apache-2.0）；含改编自 browser-use 1.0.12 官方 Skill 的 MIT 文本；运行期 requirements 安装 browser-use 1.0.12 / browser-harness 0.1.16，不随 zip 分发代码；许可见 zip 内 LICENSE.browser-use / LICENSE.browser-harness 与 THIRD_PARTY_LICENSES/browser-use-MIT.txt、browser-harness-MIT.txt。
- 官网官方插件市场 computer-use 条目（当前 plugin-ee28a5b45893，0.1.1）：外层集成代码/文档按 LICENSE（Apache-2.0）；包含 DSH CUA 0.3.0-rc.2 原生 helper（macOS arm64/x64、Windows x64）与 MIT 许可文件 LICENSE.dsh-cua / LICENSE.dsh-cua-windows；helper 内 Cua Driver、computer-use-icon、frame-forwarding 许可见包内 LICENSE.*；Windows helper 另含第三方 .NET 程序集，许可需随上游包核对。
- 插件索引 ./plugins/index.json 记录版本、格式、许可、文件 SHA-256。

## 5. 维护规则（新增/二次改动时必做）

1. 先确认上游许可与 Apache-2.0 兼容；保留版权、许可文本与文件头；不得删除/改写上游声明。
2. 代码/素材分三类登记：① 修改/衍生（写清改了哪些文件、原因、日期）；② 原样 vendored（版本、URL、commit/tag、SHA-256、许可文件）；③ 仅协议/思路参考（写清未复制代码）。
3. 在 vendor 目录或 THIRD_PARTY_LICENSES/ 保存上游许可全文与来源；更新本文件、[NOTICE](NOTICE)、根 [NOTICE ](NOTICE)、vendor README；插件内改动还要更新 zip 内 README/NOTICE、升 version、用 tools/repackage_plugin.py 重打包（DSH 加 --allow-dsh），并更新 tests/unit/test_plugin_packages.py 与版本引用。
4. 模型/数据/用户素材单列，不与代码许可混同；用户提供素材需注明来源与使用范围，不默认按 Apache-2.0 授权。
5. 作者/版权统一：Schear.kai <Schear.kai@gmail.com>。源码文件头沿用仓库既有写法（Author: Schear.kai / Email: Schear.kai@gmail.com；同一邮箱，地址大小写不敏感）；开源文件、NOTICE 与元数据使用 Schear.kai@gmail.com。
6. 更新 tests/unit/test_docs.py 的开源校验（每个项目 LICENSE/NOTICE/OPEN_SOURCE 存在及关键归属）并运行测试；更新 README/相关文档。
