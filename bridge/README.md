# 只接一个客户端即可

**不用安装 Codex，不需要第二个智能体。** 选择你使用的客户端，在源码根目录执行下列一条安装命令。所有命令在 Windows PowerShell 7 下执行，使用 Python 3.11 x64，NX12 须已安装且能运行 CAM。接入目录应放在源码树外，不要删除或移动源码。以下示例假设 `UGII_BASE_DIR` 已指向 NX12 安装根目录；否则在命令后追加 `-NX 'D:\Program Files\Siemens\NX 12.0'`（示例路径）。

```powershell
# 下列任选一条，目录须为新的本地目录
./bridge/install.ps1 -Directory D:\NXCam -Client DeepSeek
./bridge/install.ps1 -Directory D:\NXCam -Client WorkBuddy
./bridge/install.ps1 -Directory D:\NXCam -Client Antigravity
./bridge/install.ps1 -Directory D:\NXCam -Client CLI
./bridge/install.ps1 -Directory D:\NXCam -Client MCP
./bridge/install.ps1 -Directory D:\NXCam -Client Doubao   # 只生成远程插件模板，仍需部署
```

`-Client` 只选择生成哪份配置，不会安装客户端、购买许可、创建账号或取得授权。省略则生成全部模板，不会启动任何客户端。`-Project 'D:\CAM项目'` 仅用于 WorkBuddy / Antigravity 的可选项目配置；不指定时手工合并。若已有同名配置，切勿覆盖其他 MCP 服务。

## 在接入目录使用

无需智能体时，复制一个未编程的毫米制 PRT 到 `收件`，在接入目录执行 `./program.ps1 '示例.prt'`。它只使用本地 Python、NX 和队列，输出逐阶段 JSON，自动执行预检、编程、独立仿真、复算、导出。每步最多等待两小时；等待超时或关闭控制台不是取消任务，先用 `./nx12.ps1 nx_status <ID>` 确认状态，避免重复提交。若只要预检，使用下方分步命令。

若使用 MCP：

1. 先双击本目录的 `启动任务队列.cmd`，加工期间保留此窗口。它只运行本地队列，不开端口。多数常驻客户端也能按需启动后台任务；有些短连接客户端会在退出时关闭子进程，为避免客户端断开导致任务中止，建议先启动独立队列。空闲后 Ctrl+C 退出。中断时不自动重做已运行的任务。
2. 把独立、已保存、未编程的毫米制原件**复制**到 `收件`，只传文件名。`测试.prt`、已编程文件、链接、子目录、绝对路径和空文件拒绝。请只放允许所有接入者处理的文件。机床、材料去除、过切检查均为离线模型，不提供 NC 或机床控制。
3. 接入下面任意客户端。先用 `nx_doctor` 看 8 个工具与 `worker_active`，再预检。许可证由真实 NX 任务验证，不由 doctor 保证。客户端中没有工具时重新加载项目，检查项目授权和本地进程权限。
4. 可直接对 Agent 说：**用 nx12cam 预检收件箱中的“示例.prt”。若支持则离线编程，等待完成，重新仿真、复核，均成功后导出。每次轮询状态，告诉我 PRT 和报告路径，不生成 NC。**
5. 成功后文件位于 `交付/<导出任务ID>/`。PRT 和报告留在工作站，接口不上传模型。不把 `运行记录` 中的候选件当成交付。自动检查不等于整机验证；另按主 Skill 在独立 UG 窗口检查，不接管已开启的 NX。

## 客户端配置

| 客户端 | 操作 |
| --- | --- |
| WorkBuddy | 可选生成工作区 `.workbuddy/mcp.json`。在工作区加载并授权本地 MCP，若版本不读项目文件，则把 `WorkBuddy.json` 的 `nx12cam` 项合并到客户端的 MCP 配置，不要替换其他服务。 |
| Google Antigravity（反重力） | 可选生成项目 `.agents/mcp_config.json`。若版本只支持全局配置，用 Manage MCP Servers / View raw config 合并 `Antigravity.json` 中的 `mcpServers.nx12cam`，刷新服务。不要同时启用两份。 |
| DeepSeek Harness | 在本目录 PowerShell 7 运行 `./DeepSeek.ps1 --profile headless --dump-config` 可检查本地组合（不要分享完整配置）；平时用 `./DeepSeek.ps1 --profile tui` 或 `./DeepSeek.ps1 web`。实际插件是 `@deepseek-ai/dsh-mcp-client`，工具名如 `mcp__nx12cam__nx_plan`。`DeepSeek.patch.yml` 为 Cordis patch 数组（JSON 是 YAML 子集），不是 mcpServers 配置。桌面版需支持该插件并加载该 patch，不要覆盖原配置。 |
| 豆包工作模式 | `Doubao/插件` 为远端 MCP 插件模板，**未联网发布**。默认地址 `.invalid` 故意不可用。云端不能通过 127.0.0.1 访问你的电脑。需要经你批准的 HTTPS 域名、访问控制和插件平台权限。见下节。若工作模式允许 Windows 本地命令，也可以直接使用下面的 CLI，不等于云端 MCP 联调。 |
| 其他客户端 | 若支持 stdio，将 `mcp.json` 中的 `nx12cam` 合并到本机。若仅支持 MCP 远程协议，使用下节的受控 HTTPS 接入。 |

工作区配置仅限当前机器，迁移请重新生成绝对路径。没有改动用户全局配置或自动授权。以上项目文件由 configure.py 的 `--project` 创建，非所有客户端版本都自动加载。

## 工具与命令行

| 命令 | 入参 | 用途 |
| --- | --- | --- |
| `nx_doctor` | 无 | 依赖、路径和工作进程状态 |
| `nx_analyze` / `nx_plan` | `filename` | 识别支持的几何 / 提案，不生成 PRT |
| `nx_program` | `filename` | 建件、另存、独立重开再生及 IPW 初筛 |
| `nx_status` | `job_id` | 查询任一任务的排队、阶段、完成结果或错误 |
| `nx_simulate` | 原 `nx_program` 的 `job_id` | 另起 NX 从副本重生成、仿真并对比网格，不是整机运动仿真 |
| `nx_verify` | 原 `nx_program` 的 `job_id` | 复算归档证据和 PRT 哈希，不启动 NX |
| `nx_export` | 原 `nx_program` 的 `job_id` | 要求最近的仿真、复算均成功；再次复核后发布可编辑 PRT 和中文报告 |

除 doctor、status 外都是异步任务。`queued` / `running` 每 5–15 秒查询一次，`done` 后读 `result`；`failed` 停止。后续三项使用**原编程 ID**，但分别轮询各自新返回的 ID。活动任务的相同请求合并，完成后再次提交会产生新任务。另一个 NX 编程进程占用锁时仅在尚未启动 NX 且无部分输出的情况下有限重试；几何不支持、检查失败不放宽标准。查看本地 `运行记录/worker.log`、队列控制台和对应任务目录的 `.log`。`./nx12.ps1 resume` 可唤醒未开始的任务；已中断的任务标记失败，确认本机 NX 状态后人工重提。

```powershell
# 在接入目录执行；文件名替换为实际收件文件
./nx12.ps1 nx_doctor
$p = ./nx12.ps1 nx_plan '示例.prt' | ConvertFrom-Json
./nx12.ps1 nx_status $p.job_id
# 预检成功、用户明确要求编程后
$j = ./nx12.ps1 nx_program '示例.prt' | ConvertFrom-Json
./nx12.ps1 nx_status $j.job_id
# 上一步 done 后依次提交，逐项确认完成再提交下一项
$v = ./nx12.ps1 nx_simulate $j.job_id | ConvertFrom-Json
./nx12.ps1 nx_status $v.job_id
$c = ./nx12.ps1 nx_verify $j.job_id | ConvertFrom-Json
./nx12.ps1 nx_status $c.job_id
$x = ./nx12.ps1 nx_export $j.job_id | ConvertFrom-Json
./nx12.ps1 nx_status $x.job_id
```

## HTTP 与豆包

- HTTP 不随客户端自动开启。在独立终端通过受信任的密钥管理方式设置 `NX12_MCP_TOKEN`（至少 32 位随机 ASCII 字符，不提交到代码、不粘贴给模型），运行 `./nx12.ps1 http --port 18632`。只监听 `127.0.0.1`。所有调用均使用 `Authorization: Bearer <token>`，不接受浏览器 Origin。请勿将端口直接暴露到互联网。
- `POST /mcp`：MCP Streamable HTTP。支持 SDK v1 握手，另实现 2026-07-28 的 `server/discover`、`tools/list`、`tools/call` 和 ping 子集。`POST /api/nx_plan` 等：JSON 参数对象，如 `{"filename":"示例.prt"}`；`/api/nx_status` 传 `{"job_id":"..."}`。请求需携带 Content-Length，最多 64 KiB。
- 豆包云端接入须由管理员配置能从平台访问的 HTTPS 代理，**只放行 `/mcp`**。代理必须先验证授权用户或服务身份，再为上游注入本地 Bearer、将 Host 设为 `127.0.0.1:18632`，保留 MCP 请求头、正确转发响应和超时；不得提供匿名访问。共享队列没有多租户隔离，限单一受信任环境。文件名、路径与尺寸等元数据可能进入客户端上下文，敏感件不应接云端。
- 复制插件模板，改 `mcp.json` 中 `.invalid` 为已批准地址，依据实际平台身份验证方式配置授权和必要元数据，使用平台校验、授权并测试。不要将本地令牌打进插件。未配置 HTTPS、认证和实际平台联调前仅是本地接口测试，不能视为豆包已上线。

## 连接自检

从源码根目录运行，仅执行与你所选配置对应的测试。DeepSeek 测试需 Node 和已安装的 Harness MCP 客户端；非默认安装可用 `DSH_MCP_PLUGIN` 指向插件入口。HTTP 测试只临时监听回环接口，自动生成测试令牌并在结束时关闭。自检不会登录模型账号，也不等于在客户端完成了一轮对话。

```powershell
$py = 'D:\NXCam\.venv\Scripts\python.exe'
& $py -B -X utf8 bridge/smoke.py D:\NXCam WorkBuddy
& $py -B -X utf8 bridge/smoke.py D:\NXCam Antigravity
node bridge/check_dsh.mjs D:\NXCam\DeepSeek.patch.yml nx_doctor
& $py -B -X utf8 bridge/smoke.py D:\NXCam http
```

若只想从已安装的环境生成另一份配置，执行 `& $py -B -X utf8 bridge/configure.py D:\NXCam --client Antigravity --nx $env:UGII_BASE_DIR`。配置程序只新增文件，对内容不同的同名文件报错。迁移运行环境请使用新目录。接入目录内的所有文件均不随源码分发。
