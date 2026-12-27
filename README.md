# 青色三球练习工具

用于 Windows 下 Aimlabs 的 Gridshot 类静止青色球。程序读取游戏窗口像素，识别球心，通过 Windows 标准相对鼠标输入调整视角。只在画面确认准星位于球内后点击。

**请只在获准的本地练习环境使用。** 自动化可能违反 [Aimlabs 服务条款](https://aimlabs.com/terms-of-service) 并带来账号风险。程序无法判断游戏是否联网、是否上传分数或是否处在排行模式，也不会阻止游戏自行上传。请勿用于排行榜或比赛。

## 安装

1. 在 Windows 上安装 [64 位 Python 3.13](https://www.python.org/downloads/windows/)。使用传统安装程序时，请勾选将 Python 加入 PATH。
2. 在本仓库页面选择 **Code → Download ZIP**，解压到任意目录。也可以使用 `git clone https://github.com/zzacking/aimlabs-gridshot.git`。
3. 在包含 `requirements.txt` 的目录打开 PowerShell，依次运行以下命令。

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   如果系统没有 `py`，先用 `python --version` 确认是 Python 3.13，再用 `python -m venv .venv` 替代第一行。
4. 双击 `check.cmd` 验证启动。两个启动脚本都会使用项目目录里的 `.venv`，无需手动激活。若移动了项目目录，请在新位置重新建立虚拟环境并安装依赖。

### 配置 Aimlabs 安装位置

只读截图检测可直接使用。练习模式需要本机已安装并运行 Aimlabs。默认会尝试 Steam 标准安装位置，并兼容本项目原本的 D 盘路径。若找不到游戏，在 Steam 库中右键 Aimlabs，选择 **管理 → 浏览本地文件**，复制 `AimLab_tb.exe` 的完整路径，再从项目目录运行以下命令。请将示例路径换成自己的。

```powershell
$env:AIMLABS_EXE = 'E:\SteamLibrary\steamapps\common\Aim Lab\AimLab_tb.exe'
.\practice.cmd
```

该设置对当前 PowerShell 窗口有效。需要双击启动时，可在 Windows 用户环境变量里添加 `AIMLABS_EXE`，值填游戏程序的完整路径。

## 双击使用

1. 双击 `check.cmd` 检测本机回放缩略图，或把 PNG、JPG 截图拖到它上面。它只显示候选球的中心坐标、半径和检测耗时，不操作鼠标。
2. 进入获准的练习场景，选择青色三球，使用 VALORANT 灵敏度配置，关闭随机灵敏度、Y 轴反转和鼠标平滑。保存设置后双击 `practice.cmd`，切回游戏。默认等待按键。
3. 先在游戏里点击开始，等计时器从 01:00 跳到 00:59 后，按住 **F6** 试瞄，松开停止。确认准星对准球后，再单独按住 **F8** 自动瞄准并点击。切换模式前先松开两个键。脚本不负责开局，提前按键可能在倒数阶段触发保护停止。
4. 松键暂停，**F10** 退出。键盘默认使用多媒体功能时可配合 Fn。切换窗口、显示光标、按 Alt 或 Esc 也会中止当前操作，需要松开后再按。控制台统计的是发出点击数，游戏是否判定命中要看游戏反馈。

## 排查

- 没反应时，先看控制台。启动时至少要有两个大小相近、完整可见的青色圆球。只识别指定安装路径下的游戏窗口。若独占全屏截不到画面，可用无边框窗口。请勿使用黑边、偏移准星、开镜或改色主题。
- 若输入后画面不动、反复修正或目标丢失，程序会停止本轮。检查灵敏度和配置，改完后重启脚本。若游戏拒绝模拟输入，请停止使用。
- 默认点击间隔下限为 32 毫秒。可在本目录 PowerShell 运行 `.\practice.cmd --interval 45` 调整。范围为 16 至 500 毫秒。降低下限可能让武器来不及响应。截图、渲染、判定和目标刷新都会影响速度。

## 本机实测

在 2560 × 1600 的官方 Gridshot 同一局中做了两次限时测试。测试结束后游戏已暂停。

| 指标 | 初版 8 秒 | 调整转向和截图区域后 3 秒 |
|---|---:|---:|
| 游戏画面 | 353 → 24,479 分，精准度显示 100% | 开始时 24,479 分，暂停前未读到更新后的分数 |
| 发出点击 | 64 | 36，包含重试 |
| 首次转向至确认对准的中位耗时 | 73.17 ms | 16.04 ms |
| 点击时估计球心偏差中位数 | 15.62 px | 2.00 px |
| 处理帧率 | 69 FPS | 70 FPS |

每次点击都有可能遇到武器冷却、画面延迟或目标未刷新的情况。第二次测试中连续两次点击的坐标相同，因此不能用点击数推算击球数或整局分数。此后增加了重试计数和本轮自适应间隔。若短间隔点击后目标仍在原处，程序会适当延长间隔。这项改动仅通过离线测试。

## 实现和验证

默认读取最近保存的玩家配置，访客模式需另加 `--guest`。支持 VALORANT 和 Aim Lab 配置。实测发现本机 VALORANT 1.4 的首次转向只达到预计幅度的约 71%，因此仅对这一组配置将输入量放大 1.4 倍。未改动游戏设置。

可选参数 `--practice --trial 3` 启用单次 3 秒测试。此模式只需轻按一次 F6 或 F8，松键不会提前停止。F10 可中断，程序最多等待按键 30 秒。双击 practice.cmd 仍为松键即停的普通模式。

检测使用缩小图、HSV 阈值与轮廓形状，优先选离准星最近的目标。移动后先截准星附近的小区域，未确认瞄准时再回到大区域。画面不变时不会重复累加移动量。算法思路参考了 [ruali-dev 的 OpenCV 示例](https://github.com/ruali-dev/aimlab-gridshot-with-opencv-python)、[Alexyei 的实验](https://github.com/Alexyei/aimlabbot) 和 [角度换算资料](https://github.com/CHINOBv/AimTrainer/blob/main/docs/valorant-mechanics.md)。

在本目录运行 `.\.venv\Scripts\python.exe -m unittest -v` 可执行离线测试。测试模拟鼠标输出，覆盖不同分辨率、透视误差、延迟、失焦和松键。缩略图识别和模拟测试无法验证实际游戏的鼠标响应、命中率或得分。
