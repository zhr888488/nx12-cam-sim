# NX12 CAM Sim

**给一个未编程的 `.prt`，在本机生成一份可编辑的 NX12 CAM `.prt` 和中文复核报告。** 仅用于离线仿真。当前版本 `v0.1.0-beta.1`。

[English](README.en.md) · [接入一种客户端](bridge/README.md) · [工艺范围与复核](SKILL.md) · [测试说明](docs/validation.md)

不必安装 Codex，不需要多个智能体协作。DeepSeek Harness、WorkBuddy、Google Antigravity（反重力）任选一个；也可只用命令行，不需要模型账号。客户端只负责发起请求与读取结果，识别几何、生成刀轨和仿真均由本机程序与 NX 完成。

```text
一个客户端 / 本地命令行 → 本机任务队列 → NX12 CAM → 独立重开与再生 → IPW 比对 → PRT + 复核.md
```

## 快速开始

准备 Windows x64、PowerShell 7、Python 3.11 x64，以及已配置许可证、标准 CAM 模板和 sim01/sim06 机床库的 Siemens NX 12。安装时需要获取 Python 依赖；不向 NX 内嵌 Python 安装包。请使用可信来源的零件。

**1. 从解压后的源码根目录安装。** 路径为示例，`-NX` 指向含 `NXBIN` 的安装目录，`-Directory` 指向源码外的新目录。示例只生成 WorkBuddy 配置。按需把 `WorkBuddy` 换成 `DeepSeek`、`Antigravity`、`MCP` 或 `CLI`。

```powershell
./bridge/install.ps1 -Client WorkBuddy -Directory 'D:\NXCam' -NX 'D:\Program Files\Siemens\NX 12.0'
```

**2. 使用你自己的客户端。** 将独立、未编程的毫米制零件复制到 `D:\NXCam\收件`，双击接入目录的 `启动任务队列.cmd` 并保持窗口打开。它只是本机队列进程，不是另一个智能体。按照下表任选一行，允许加载本地 MCP。手动合并配置时保留原有服务。

| 选择 | 安装参数 | 在接入目录中的操作 | 已验证到哪一步 |
| --- | --- | --- | --- |
| DeepSeek Harness | `-Client DeepSeek` | 已安装并配置 dsh 的用户运行 `./DeepSeek.ps1 --profile tui` | 实际 Harness MCP 插件；非普通网页对话 |
| WorkBuddy | `-Client WorkBuddy` | 导入 `WorkBuddy.json` 中的 `mcpServers.nx12cam` | SDK 加载该配置并调用工具，未做桌面对话验收 |
| Antigravity | `-Client Antigravity` | 把 `Antigravity.json` 的服务合并进 MCP 配置并刷新 | 同上 |
| 其他本地 MCP 客户端 | `-Client MCP` | 加载 `mcp.json` 中的 stdio 服务 | 标准 MCP SDK 自检 |
| 无智能体 | `-Client CLI` | 直接执行下面的一条编程命令 | 本地 NX 流程 |
| 豆包工作模式 | `-Client Doubao` | 仅远端插件模板，见[部署前提](bridge/README.md#http-与豆包) | 本地 HTTP 测试，不是云端验收 |

**3. 发送这句话**，把 `示例.prt` 替换为实际文件名。客户端不需要获得整个磁盘的访问权限。

> 请用 nx12cam 检查环境，预检收件箱里的“示例.prt”。如果支持，请离线编程，依次重新仿真、复核、导出。逐项等待完成，失败就停止，告诉我原因和任务 ID。返回 PRT 和报告相对路径，不生成 NC。

也可跳过客户端，在接入目录执行（此方式会自动唤醒本机队列）：

```powershell
cd D:\NXCam
./program.ps1 '示例.prt'
```

**4. 查看 `交付/<导出任务ID>/`。** 里面应有 `*_已编程_仿真待验_v3.prt` 和 `复核.md`。若未通过检查，查看 `运行记录`，不要把 `candidate.prt` 当成交付件。`accepted=false` 表示仍待人工复核，不表示任务失败。

## 可以处理什么

- 支持部分规则棱柱件、平面和型腔、孔与定轴侧向特征，以及符合识别条件的多面箱体。按几何选取模拟机床、刀具及工序，建立原生关联包容体或复用符合要求的毛坯；显示半透明毛坯。
- 保存后从新进程重开再生刀路，检查刀路、材料去除、过切和碰撞记录，再比较目标与切后毛坯（IPW）。导出须独立仿真与复算均通过。
- **不保证任意零件可编程。** 不支持装配、车削、螺纹、任意自由曲面或连续五轴。已有 CAM 请使用[只读审查](SKILL.md#已有-cam-的只读检查)。不发 NC，不驱动实体机床；采样初筛不是全表面公差证明、装夹检查或整机仿真。

## 参与开发

`bridge/` 提供独立服务和安装器；`scripts/` 包含 NX Journal、工艺规划和验证；`tests/` 与 `examples/` 使用合成数据；`agents/openai.yaml` 仅为兼容的客户端提供可选显示信息，运行时不读取。参见[贡献](CONTRIBUTING.md)、[安全](SECURITY.md)、[许可](LICENSE)及[第三方说明](NOTICE.md)。
