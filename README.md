# NX12 CAM Sim

**给一个未编程的 `.prt`，在本机生成一份可编辑的 NX12 CAM `.prt` 和中文复核报告。** 仅用于离线仿真。当前版本 `v0.2.0-beta.3`。

[English](README.en.md) · [接入一种客户端](bridge/README.md) · [工艺范围与复核](SKILL.md) · [测试说明](docs/validation.md)

不必安装 Codex，不需要多个智能体协作。DeepSeek Harness、WorkBuddy、Google Antigravity（反重力）任选一个；也可只用命令行，不需要模型账号。客户端只负责发起请求与读取结果，识别几何、生成刀轨和仿真均由本机程序与 NX 完成。

```text
一个客户端 / 本地命令行 → 本机任务队列 → NX12 CAM → 独立重开与再生 → IPW 比对 → PRT + 复核.md
```

**v0.2.0-beta.3：** 移除遮挡 UG 的进度浮窗，前台和后台统一沿用本机 NX 语言；没有设置时默认简体中文。刀轨与切后工件仍在 UG 中显示，进度改看控制台或 `nx_status`。[升级与语言设置](bridge/README.md#升级和界面语言) · [更新记录](CHANGELOG.md)

**遇到 `03_REST_D2` 空刀轨？** 程序先读取实际余料，再以原参数重试。后台在严格限定的条件下可另开一次 NX 重建，仍无有效刀轨就停止，不会跳过清根交付。旧版用户请从新源码安装到新的接入目录，再提交原始未编程件。详见[恢复条件](docs/validation.md#清根空刀轨)。

## 想在前台看 NX 编程？

从解压的源码根目录运行下面这条命令。需要本机交互桌面、NX12 CAM、.NET Framework 4.x 编译器和带 Tk 的 Python 3.11。已装后台版时使用不同的接入目录。

```powershell
./bridge/install.ps1 -Live -Client CLI -Directory 'D:\NXCamLive' -NX 'D:\Program Files\Siemens\NX 12.0'
```

双击接入目录的 **前台自动编程.cmd**，选择受信的原始 `.prt`。它会复制到收件箱，同名不同内容不会覆盖。预检后会打开独立 UG 窗口，显示毛坯和工序树，按刀轴换视角，逐道生成并回放。**不要编辑或切换该窗口的零件。** 计算时视图可能暂停刷新。前台另存仿真副本时不请求生成图纸 CGM 预览，以免隐藏图页触发交互提示；不修改原件。副本不能替代正式图纸归档。窗口正常退出后还有后台重开、仿真和复算；等控制台给出交付路径再打开结果。

`-Client` 也可换成一种本地客户端，前台策略由本机配置决定。不开 `-Live` 仍是后台模式。每道刀轨回放后，NX 显示当道切后的三维工件（3D IPW），再生成下一道。刀轨长度和去料体积写入 `display/live.log`，不再弹出进度窗。按工序刷新，不是逐插补点动画或整机运动仿真。新增的六棱柱分支只识别特定组合的六角腔、底部凸台和径向特征；圆刀清角仍有残留，需按图纸复核。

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
