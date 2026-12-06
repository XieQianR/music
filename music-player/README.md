# 音乐 · 桌面播放器

PySide6 写的本地 + 在线音乐播放器。核心设计是**音源插件化**：主程序不认识任何具体平台，
换音源 = 换一个 `.py` 插件文件，可以热重载、也可以从远程清单更新。

![界面预览](docs/preview.png)

## 怎么跑起来

**方式一：双击运行**

```
启动音乐.bat
```

**方式二：PyCharm**

1. PyCharm → 打开 → 选目录 `D:\workbuddyfiles\music-player`
2. Settings → Project → Python Interpreter → Add → Existing → 选
   `D:\workbuddyfiles\music-player\.venv\Scripts\python.exe`
3. 右键 `main.py` → Run

**方式三：命令行**

```bash
.venv\Scripts\python main.py
```

依赖已经装在工程内的 `.venv` 里（PySide6 6.12 + mutagen + requests），换机器时：

```bash
python -m venv .venv
.venv\Scripts\pip install PySide6 mutagen requests
```

## 已经能用的功能

| 模块 | 状态 |
|---|---|
| 本地曲库 | 扫描目录、SQLite 索引、读取标签/封面/内嵌时长、无标签时从「01. 歌名 - 歌手」推断 |
| 播放 | 播放/暂停/上下曲/进度点击跳转/音量/静音、列表循环·单曲循环·随机 |
| 歌词 | 同名 `.lrc` 自动加载、逐行滚动高亮；在线音源可提供歌词 |
| 在线搜索 | 音源下拉切换、后台线程搜索、双击播放 |
| 换音源 | 界面「添加 JS 音源」粘洛雪格式 `.js` 地址即可；「添加自定义音源」用 JSON 描述普通接口；也可放 `.py` 插件（同名 id 覆盖内置），均热重载 |
| 内置音源 | 本地音乐、**网易云音乐（官方免费外链）**、网络电台、公共版权音源 |
| 下载 | 队列 + 断点续传 + 进度/速度、自动写入 title/artist/album 标签 |
| 音源更新 | 设置里填更新清单地址，比对版本后自动下载新插件并热加载 |
| 快捷键 | 空格 播放/暂停 |

## 目录结构

```
music-player/
├── main.py                 # 入口
├── app/
│   ├── config.py           # 路径与配置
│   ├── core/
│   │   ├── library.py      # SQLite 曲库 + 扫描线程
│   │   ├── metadata.py     # 标签/封面读取
│   │   ├── playback.py     # QMediaPlayer 封装 + 队列与模式
│   │   ├── downloader.py   # 下载队列
│   │   ├── plugin_mgr.py   # 插件加载 / 重载 / 远程更新
│   │   ├── lx_runtime.py   # QuickJS 里跑洛雪 JS 脚本（补齐 globalThis.lx）
│   │   └── quiet.py        # 把 ffmpeg 日志压到「警告及以上」
│   ├── providers/          # 内置音源
│   │   ├── base.py         # 接口定义（Track / BaseProvider）
│   │   ├── local.py        # 本地音乐
│   │   ├── netease.py      # 网易云音乐（官方免费外链）
│   │   ├── demo_radio.py   # 网络电台（开箱可用）
│   │   ├── demo_archive.py # Internet Archive 公共版权音频
│   │   ├── custom_api.py   # 通用 JSON 音源（自定义音源的执行引擎）
│   │   ├── lx_source.py    # JS 脚本音源（下载/校验/缓存/镜像回退）
│   │   ├── _template.py    # 新音源模板（_ 开头不会被加载）
│   │   └── _example_itunes.py  # 完整可跑的示例插件（同样不自动加载）
│   └── ui/                 # 界面
│       ├── custom_source_dialog.py  # 「添加自定义音源」对话框（JSON）
│       └── lx_source_dialog.py      # 「添加 JS 音源」对话框（粘地址）
├── tools/
│   ├── new_plugin.py       # 生成插件骨架 / 安装示例到 data/plugins
│   └── probe.py            # 命令行调试音源（搜索/解析/歌词/播放）
├── docs/
│   ├── plugins.md          # 音源接口说明（写 .py 插件看这个）
│   └── custom-source-example.json  # 自定义音源示例配置
└── data/                   # 运行时生成：music.db / config.json / plugins / custom_sources / lx_sources / cache
```

## 网易云音源是怎么工作的

搜索走公开的 web 搜索接口，播放和下载走**官方免费外链**：

```
https://music.163.com/song/media/outer/url?id=<歌曲ID>.mp3
```

- 非付费曲目（`fee` = 0 / 8）会 302 跳到 CDN，拿到 128k mp3，可直接播放、可下载
- VIP / 付费专辑 / 已下架曲目会重定向到 `/404` 的 HTML 页面 → 插件会识别出来，
  播放时底部提示「没有免费外链（VIP 专享）」，不会静默失败
- 直链带时效签名，解析结果缓存 15 分钟，过期自动重新解析
- 封面在解析时顺手下载到 `data/cache/covers/`，歌词走公开歌词接口

**没有做任何绕过**：不用登录态、不碰加密参数，能拿到的就是版权方允许免费试听的那部分。

## 加音源：不用写代码（JSON 描述）

「设置 → 添加自定义音源」，填一个**返回 JSON 的搜索接口**就能加一个音源，主程序一行不用改：

| 页签 | 填什么 |
|---|---|
| 基本信息 | 音源 ID、显示名称、是否支持下载/歌词 |
| 搜索与字段映射 | 搜索地址（含 `{kw}` `{page}` `{limit}`）、结果列表路径、每个字段的取值路径 |
| 播放与歌词 | 播放地址模板（含 `{id}`）或结果里的直链字段、歌词地址、Referer/UA |

点「测试搜索」会当场列出前几条结果并解析出播放地址，配置对不对一眼就能看出来；保存后写入
`data/custom_sources/<id>.json`，**立刻出现在顶部音源下拉里**，无需重启。
选中表里某一行可以「编辑选中」「删除选中」——只对自定义音源生效，内置音源和 `.py` 插件请改源文件。

配置长什么样（可直接复制到 `data/custom_sources/` 用）：

```json
{
  "id": "radio_diy", "name": "我的电台", "version": "1.0.0",
  "supports": ["search", "stream"],
  "search": {
    "url": "https://de1.api.radio-browser.info/json/stations/search?name={kw}&limit={limit}",
    "list_path": "",
    "map": {"id": "stationuuid", "title": "name", "artist": "country", "url": "url_resolved"}
  },
  "stream": {"check": false}
}
```

现成的例子在 [docs/custom-source-example.json](docs/custom-source-example.json)，
也可以在对话框里点「填入示例」一键带出（radio-browser 公开接口，开箱能搜能播）。
通用 JSON 音源的实现是 `app/providers/custom_api.py`，字段含义写在文件头注释里。

**JSON 描述做不到的情况**：接口需要登录态、加密参数或复杂签名时，直链拿不到——这种就得写
`.py` 插件（见下），或者用下面这条更省事的路。

## 加音源：粘一个地址（洛雪 JS 脚本）

网上现成的**洛雪音乐（LX Music）自定义音源**都是 `.js`。这类脚本是代码，能自己做多源竞速、
签名、KRC 歌词转 LRC，所以直接拿来用比重新描述接口靠谱。

「设置 → 音源插件 → 添加 JS 音源」→ 粘地址 → 「下载并读取」→ 选平台/音质 → 「测试搜索」→ 保存：

```
https://raw.githubusercontent.com/pdone/lx-music-source/main/feichangdao/latest.js
```

- 程序内置 **QuickJS** 跑脚本，补齐 `globalThis.lx` 的 `request / on / send / EVENT_NAMES`
- 脚本全文缓存在 `data/lx_sources/<id>.json`，**断网也能用**；地址更新后「编辑选中 → 下载并读取 → 保存」
- GitHub raw 直连不通会自动换镜像（`ghproxy.net`、`gh-proxy.com`、jsDelivr）
- 拿到直链会先取 1 字节试探，403/410 会报「这首可能受版权限制」，而不是 Qt 那句 `Could not open file`

实测：`feichangdao` 脚本在酷我平台搜「告白气球」→ 320k mp3 直链 → 真播。它的网易云接口已 404
失效——这类聚合脚本上游随时会挂，换平台/换脚本是常态。细节见 [docs/plugins.md](docs/plugins.md) 第九节。

## 换 / 加音源（插件接口一直保留）

主程序只认 `BaseProvider` 接口，**换音源就是换一个 `.py` 文件**——不用改界面、不用重新打包、不用重启。
完整接口说明（字段表、调用时机、5 个坑、完整示例）：**[docs/plugins.md](docs/plugins.md)**

| 放哪里 | 效果 |
|---|---|
| `data/plugins/xxx.py` | 外部插件：同名 `id` **覆盖内置**，删文件即卸载，可被远程更新 |
| `data/custom_sources/xxx.json` | 自定义音源：JSON 描述接口，界面上添加/编辑/删除 |
| `app/providers/xxx.py` | 内置插件：随程序分发 |

三步换源：

```bash
python tools/new_plugin.py mysource "我的音源"    # 1. 生成骨架到 data/plugins/
                                                  # 2. 改里面的 search() / resolve()
python tools/probe.py mysource 关键字              # 3. 命令行验证搜索/解析/歌词/播放
```

然后在「设置 → 重新加载插件」，顶部「音源」下拉就多一项，选中即切换（会写进 `config.json`）。

现在 `data/plugins/itunes.py` 里装的就是一个**真实可跑**的示例（iTunes 30 秒试听）：
可以直接在下拉里切过去听；不想要就删掉这个文件 → 重新加载插件，下拉里立刻消失。
写插件时 `python tools/probe.py` 是主力工具，它会直接告诉你搜索耗时、直链是否拿到、
HTTP 状态、播放 4 秒后的状态与错误，比开界面点列表快得多。

## 插件远程更新

设置里填「插件更新清单地址」，清单是 JSON：

```json
{
  "plugins": [
    {"id": "mysource", "version": "1.0.1", "url": "https://example.com/mysource.py"}
  ]
}
```

点「检查更新」后，版本比本地新才会下载，落到 `data/plugins/<id>.py` 并立刻重载，不用重启程序。

## 需要注意的地方

- **没有内置任何绕过版权限制的接口。** `netease` 用的是官方免费外链，能播的只有平台允许免费试听的曲目；要接其他平台，请自行填入合规的接口地址，框架、模板、更新机制都已就绪。
- **下载功能面向你有权使用的内容**（自己购买/订阅的曲目、自己上传的作品、公共版权音频）。请不要用它批量抓取受版权保护的作品。
- `demo_archive`（Internet Archive）在国内网络通常需要代理才能访问；`netease` 和 `demo_radio` 都是直连的。
- 不需要 ffmpeg：Qt 自带 mp3/flac/wav/m4a 解码。只有想做「无损转码」时才需要它。
- 控制台里 `Input #0, mp3, from ...` 这类流信息噪音已被 `app/core/quiet.py` 关掉
  （调 `avutil` 的 `av_log_set_level` 到 WARNING 级），**警告和错误仍然会打印**；
  剩下的 `[av1_mf] could not find any MFT` 本身是 WARNING 级，属于 Windows 找不到 AV1 硬件编码器的正常提示，与播放无关。
- 想打包成 exe：`pip install pyinstaller`，然后
  `pyinstaller -w -F --add-data "app;app" main.py`（`app/providers` 需要随之一起打包）。
