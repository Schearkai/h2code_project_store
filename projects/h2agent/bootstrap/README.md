# h2agent 初始化内容 / bootstrap assets

本目录是 .h2/ 被删除或迁移到新电脑时的重建源（与仓库代码、project/sys/data 账号数据一起）：

- workspace/：每个用户工作区的模板（.gitignore、.h2agent/assets.json、.h2agent/mcp.json、.h2agent/skills/）。
  .h2 不存在时由 home.ensure / workspace_env.ensure_layout 复制到 .h2/workspace/<user>/；已有文件不覆盖。
- shared/plugins.json：默认共享插件清单（name/spec），默认空（不预装任何插件）；作为「打包默认」使用，system 显式安装/从插件市场安装的共享插件写入运行期清单 .h2/shared/plugins.json（不修改本文件）；重启/迁移 .h2 保留已装插件，删除 .h2 后运行期清单清空，仅按本默认文件重建（空 → 基础 5 模式）；插件包提供 presets/<id>.patch.yml 时，安装/启用后其模式自动出现在 system 可用模式（停用/卸载即消失）。
- shared/mcp.json：system 共享 MCP 服务器定义；每个用户可在工作区 .h2agent/assets.json 的 mcp_disabled 中启停。
- 系统共享技能在仓库 dsh/skills/；DSH 工具由 runtime 提供，每用户在 .h2agent/assets.json 中启停（tools_disabled）。

## .h2 生命周期

- .h2/ = 运行态 + 用户数据：DB、用户 profile 缓存、会话、上传、回收站、密钥、用户工作区（代码/文档/.git/.tmp/.h2agent）。
- 删掉 .h2/ 后启动 h2agent：自动重建目录、DB schema、各系统用户工作区与默认资产、profile、guard/rm、共享技能、共享 MCP 与共享插件（默认清单为空；运行期安装的共享插件随 .h2 清空）；不预装任何插件，仅基础 5 模式；需要插件模式时由 system 在初始化后从插件市场安装对应插件（插件包自带 presets/<id>.patch.yml 即自动发现）。会话、自动化、密钥、用户工作区文件、运行期插件安装会丢失（除非先迁移/备份 .h2）。
- 迁移 .h2 到新电脑：保持仓库路径/账号数据一致后直接启动；启动时自动补齐缺失目录、DB schema、工作区注册与资产开关；用户工作区（含 .git、.h2agent）随 .h2 保留。
- 用户自定义 skill/MCP 存工作区 .h2agent/，随工作区迁移；系统共享资产存仓库，不依赖 .h2。
