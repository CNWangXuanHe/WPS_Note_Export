# WPS 便签导出下载工具

一个基于 Python + Tkinter 的桌面小工具，用于将 WPS 便签内容导出为 JSON、Markdown 或 PDF 格式，并支持图片下载。

## 功能特点

- 扫码登录 WPS 账号，自动保存登录凭据。
- 支持导出「全部便签」和「日历提醒便签」两种模式。
- 支持按分组、月份、是否包含图片等条件筛选。
- 导出格式支持 JSON、Markdown、PDF。
- 支持下载便签中的图片到本地目录。
- 提供图形化界面与实时日志输出。

## 安装依赖

1. 确保已安装 Python 3.9+。
2. 在项目根目录打开终端，执行：

```bash
pip install -r wps_note_tool/requirements.txt
```

3. （可选）安装 Playwright 浏览器依赖，用于扫码登录：

```bash
python -m playwright install chromium
```

## 运行方式

### 方式一：作为模块运行

```bash
python -m wps_note_tool.main
```

### 方式二：直接运行入口脚本

```bash
python wps_note_tool/main.py
```

启动后，点击「登录/切换用户」扫码登录，再选择导出条件并点击「开始下载」即可。

## 打包为安装程序

项目目前**仅支持安装程序模式**。构建流程会先使用 PyInstaller 生成目录模式 EXE，再使用 Inno Setup 打包为安装程序。

### 前置要求

1. 安装 [Inno Setup](https://jrsoftware.org/isinfo.php)，并确保 `iscc.exe` 在系统 PATH 中。
   - 当前脚本使用默认英文安装界面。Inno Setup 7 默认未包含简体中文语言包；如需中文向导，请从 [Inno Setup Translations](https://jrsoftware.org/files/istrans/) 下载 `ChineseSimplified.isl` 放到 `C:\Program Files\Inno Setup 7\Languages\` 目录。
2. 建议使用 **Python 3.11 或 3.12** 进行打包（Python 3.14 与 PyInstaller 兼容性较差）。

### 构建步骤

在 Windows 环境下，直接双击或命令行运行：

```bash
build_installer.bat
```

脚本会依次完成：

1. 安装 Python 依赖 `wps_note_tool/requirements.txt`
2. 使用 PyInstaller 打包为目录模式 EXE：`build/dist/WPS便签导出下载工具/`
3. 调用 Inno Setup 生成安装程序：`build/installer/WPS便签导出下载工具_安装程序.exe`

### 安装程序行为

- 安装向导将程序目录复制到用户选择的安装路径。
- 安装完成后自动运行 `--install-deps`，为用户电脑安装 Playwright Chromium 浏览器依赖。
- 创建开始菜单快捷方式，并可选创建桌面快捷方式。
- 提供卸载入口。

> 注意：`--collect-all playwright` 会完整打包 playwright 运行库，安装程序体积较大，请耐心等待。

### 中文路径 / Python 3.14 问题

若打包时出现 `localpycs/struct.pyc` 等错误：

- 优先换用 Python 3.11/3.12 重新打包。
- 或将项目移动到纯英文路径（如 `C:\wps_note_tool`）再打包。

## 使用说明

1. 启动程序后先登录 WPS 账号。
2. 在设置面板选择：
   - 内容类型：全部便签 / 日历便签
   - 导出格式：JSON / Markdown / PDF
   - 起止月份（日历便签必填，全部便签用于格式校验）
   - 是否下载图片、仅导出带图片的便签、目标分组等
3. 点击「开始下载」，选择保存路径后等待任务完成。
4. 任务完成后可在弹窗中查看保存路径。

## 目录结构

```
WPS便签/
├── build/                      # PyInstaller / Inno Setup 构建输出目录
│   ├── dist/
│   │   └── WPS便签导出下载工具/  # 目录模式 EXE
│   └── installer/
│       └── WPS便签导出下载工具_安装程序.exe
├── wps_note_tool/              # 主程序包
│   ├── __init__.py
│   ├── main.py                 # 程序入口
│   ├── config/                 # 配置与设置
│   ├── core/                   # 核心逻辑：爬虫、解密、数据模型、S3 下载
│   ├── export/                 # 导出器：JSON / Markdown / PDF
│   ├── gui/                    # 图形界面
│   │   ├── login_dialog.py
│   │   ├── main_window.py
│   │   └── settings_panel.py
│   ├── user_manager/           # 用户认证与本地存储
│   ├── utils/                  # 日志、校验、文件工具
│   ├── tests/                  # 测试目录
│   └── requirements.txt        # Python 依赖
├── build_exe.py                # PyInstaller 打包脚本（目录模式）
├── build_exe.bat               # Windows 一键打包批处理
├── installer.iss               # Inno Setup 安装程序脚本
├── build_installer.bat         # Windows 一键构建安装程序
├── README.md                   # 项目说明
└── wps_note_gui_*.py           # 旧版单文件脚本（未改动）
```
