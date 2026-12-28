# h2code_project_store（H2Code 项目仓库）

> 作者 / Author：Schear.kai <Schear.kai@gmail.com>；许可：Apache License 2.0（见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)）。

本仓库用于发布 H2Code 官方项目包。当前收录：h2agent 项目（版本 0.17.3）。

## 目录

| 路径 | 说明 |
|---|---|
| [projects/h2agent/](projects/h2agent/) | h2agent 项目源码（独立项目包；已脱敏，文档路径统一为 ./） |
| [projects/h2agent/README.md](projects/h2agent/README.md) | h2agent 文档总览（功能、运行方式、安全、历史记录） |
| [projects/index.json](projects/index.json) | 项目清单（id、版本、路径、成品 zip、sha256、大小） |
| [dist/h2agent-0.17.3.zip](dist/h2agent-0.17.3.zip) | h2agent 成品项目包（zip 根为 h2agent/） |

## 安装与使用

h2agent 是 h2code 框架内的官方项目，需要 h2code 框架（[h2code_project](https://github.com/Schearkai/h2code_project)）：

1. 获取 h2code 框架并安装依赖（Python 3.14.x）。
2. 将本仓库的 projects/h2agent/ 放到框架的 project/h2agent/（或解压 dist/h2agent-0.17.3.zip 到 project/）。
3. 按 [projects/h2agent/README.md](projects/h2agent/README.md) 的运行方式启动与使用；项目 data/、.h2/ 首次运行自动创建，不需要也不应提交。

## 脱敏与边界说明

- 只含 h2agent 项目公开包：不含 tests/、.github/、data/、models/、.h2/、缓存、docs/UPDATE_GUIDE.md、docs/archive/（历史维护材料）与官网后台。
- 文档中本项目路径统一以 ./ 为基准；个人设备路径、部署信息与口令示例已清理或改为占位符；公开产品域名保留。
- 文档中出现的 h2code/、project/sys/、tests/ 等为 h2code 框架内路径；框架与测试不在本仓库。

## 发布

- 成品 zip 位于 dist/；同名 tag h2agent-v0.17.3 可用于创建 GitHub Release（把 dist/h2agent-0.17.3.zip 作为 Release asset 上传）。
- 更新项目时：修改源码与版本 → 重新生成 dist zip 与 projects/index.json → 更新 README/文档 → 提交并打新 tag。
