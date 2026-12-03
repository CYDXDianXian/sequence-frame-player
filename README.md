# 序列帧播放器 (Sequence Frame Player)

![Python](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/GUI-PySide6-41CD52?logo=qt&logoColor=white)
![FFmpeg](https://img.shields.io/badge/Export-FFmpeg-007808?logo=ffmpeg&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows%20%7C%20Linux-lightgrey)
![License](https://img.shields.io/badge/License-MIT-yellow)

基于 **Python + PySide6 + FFmpeg** 构建的专业桌面端序列帧播放与视频导出工具。

## 核心功能

1. **单帧拖拽 / 手动导入自动识别完整序列**
   - 直接拖入任意单张序列帧图片，自动分析同级目录前后缀与数字帧号并载入整个序列。
   - 支持复杂多数字命名（如 `shot01_v2_0042.png`）、非补零自然排序（`1, 2, ..., 10`）、缺帧检测与补齐，以及同目录多组序列一键切换。
2. **自由设定播放帧率与流畅预览**
   - 支持 `0.5` – `240.0` FPS 任意整数或小数帧率（如 `12`、`23.976`、`24`、`30`、`60`）与 `0.25x`–`2.0x` 倍速。
   - 单调高精度时钟驱动 + 后台多线程 LRU 内存帧缓存预读，支持循环、单次、往返乒乓（Ping-Pong）、倒放及入出点区间循环。
3. **自由截取序列区间导出视频并合成音频**
   - 可视化时间轴支持直接拖拽入点 `[` / 出点 `]` 或数字微调导出任意片段。
   - 支持拖入音频文件并显示波形轨道，实时音画预览，支持**「音频从头贴合导出区间」**与**「按全局时间轴同步截取音频」**两种模式，支持偏移与短音频循环。
   - 支持 **MP4 (H.264)**、**MOV (ProRes 4444 透明通道)**、**WebM (VP9 透明/常规)**、**高质量透明 GIF** 导出。
4. **动画与动效专业辅助检视**
   - 透明棋盘格 / 深灰 / 纯黑 / 纯白 / 绿幕 / 自定义背景切换
   - RGBA / 仅 RGB / Alpha 透明蒙版通道检视
   - 洋葱皮（Onion Skin）前后 1–3 帧重影对比
   - 像素画邻近采样开关（Nearest Neighbor）、水平/垂直镜像、辅助参考线
   - 一键保存当前帧快照、在系统文件管理器中定位当前帧源文件

## 环境要求

- **Python**: 3.11 及以上（推荐 3.12+）
- **依赖包**: `PySide6 >= 6.7.0`
- **FFmpeg**（用于视频/GIF 导出与音频波形解析）：
  - macOS: `brew install ffmpeg`
  - Windows: 通过 `winget install Gyan.FFmpeg` 安装并确保 `ffmpeg` 在系统 `PATH` 中

## 快速启动

### 方式一：一键启动脚本（推荐）

- **macOS**：直接双击根目录的 `start_macos.command`，或在终端运行：
  ```bash
  ./start_macos.command
  ```
- **Windows**：直接双击根目录的 `start_windows.bat`。

> 首次启动会自动创建 `.venv` 虚拟环境并安装 `requirements.txt` 中的依赖。

### 方式二：命令行手动运行

```bash
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

也可以在启动时直接传入单帧图片、序列目录或音频文件路径：

```bash
python main.py /path/to/shot_0001.png
```

## 常用快捷键

| 快捷键（macOS / Windows） | 功能 |
| :--- | :--- |
| `Space` | 播放 / 暂停 |
| `←` / `→` 或 `,` / `.` | 上一帧 / 下一帧 |
| `Shift + ←` / `→` | 快退 / 快进 10 帧 |
| `I` / `O` | 将当前帧设为入点 (In) / 出点 (Out) |
| `R` | 重置为全片区间 |
| `F` / `1` | 画布自适应窗口 / 100% 原始尺寸 |
| `B` | 循环切换画布背景（棋盘格/纯色/绿幕） |
| `H` | 水平镜像翻转画布 |
| `Cmd+O` / `Ctrl+O` | 导入单帧（自动识别序列） |
| `Cmd+E` / `Ctrl+E` | 导出所选区间视频 |
| `Cmd+S` / `Ctrl+S` | 保存当前帧快照 |

## 目录结构

```text
.
├── main.py                  # 应用入口与命令行参数解析
├── requirements.txt         # Python 依赖清单
├── start_macos.command      # macOS 一键启动脚本
├── start_windows.bat        # Windows 一键启动脚本
├── app/
│   ├── core/                # 序列识别、帧缓存、播放引擎、音频控制与视频导出
│   ├── ui/                  # 主窗口、画布视图、时间轴、检视面板、导出弹窗与主题样式
│   └── utils/               # 路径、应用图标与外部工具定位
├── assets/
│   └── icons/               # 多端图标套件 (.icns / .ico / .png)
├── scripts/
│   └── build_icons.py       # 从主视觉源图重新生成全平台图标脚本
└── tests/                   # 单元测试与无头 GUI 冒烟测试
```

## 运行测试

```bash
python -m unittest discover -s tests -v
python main.py --self-check
```

## 自动打包与发布 (GitHub Actions)

仓库已内置跨平台云端打包与发布工作流（[build-release.yml](.github/workflows/build-release.yml)），在打包前后会自动运行单元测试与 `--self-check` 自检，并为 **Windows x64**、**macOS arm64**、**Linux x64** 构建独立可执行程序（内置静态 `ffmpeg`）：

- **自动发布 Release**：推送形如 `v*` 的版本标签即可触发三端构建并自动聚合发布到 GitHub Releases：
  ```bash
  git tag v1.0.0
  git push origin v1.0.0
  ```
- **手动触发构建**：在 GitHub 仓库的 **Actions → Build & Release Cross-Platform Packages → Run workflow** 中手动触发，构建产物将作为 Artifacts 保留 30 天。

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
