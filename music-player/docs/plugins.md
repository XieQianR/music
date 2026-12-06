# 音源插件：接口说明与更换方式

主程序**不认识任何具体平台**，只认一个接口。所以「换音源」永远只是换一个 `.py` 文件，
不用改界面、不用重新打包、不用重启。

> 只想加一个自己的音源、又不想写 Python？有两条路：
> **洛雪（LX Music）格式的 `.js` 脚本**——在「设置 → 添加 JS 音源」粘一个地址就行（见「九」）；
> **普通 HTTP 接口**——用「添加自定义音源」填一份 JSON 描述（见「八」）。

---

## 一、四种替换方式

| 方式 | 放在哪 | 特点 |
|---|---|---|
| 内置 | `app/providers/*.py` | 随程序分发，改它要动工程代码 |
| **自定义（免写代码）** | `data/custom_sources/*.json` | 界面可增删改，热加载 |
| **JS 脚本（免写代码）** | `data/lx_sources/*.json` | 洛雪 LX 格式 `.js`，粘地址即加，脚本缓存在本地 |
| **外部（推荐）** | `data/plugins/*.py` | **同名 `id` 覆盖内置**；删文件即卸载；可被远程更新 |
| 远程更新 | 设置里填「更新清单地址」 | 比对版本号，自动下载到 `data/plugins` 并热加载 |

加载规则（`app/core/plugin_mgr.py`）：

- 依次扫 `app/providers` → `data/custom_sources` → `data/lx_sources` → `data/plugins`，**后面的覆盖前面的**
- 文件名以 `_` 开头不加载（所以 `_template.py`、`_example_itunes.py` 是安全的）
- `base.py`、`custom_api.py`、`lx_source.py` 不当作插件
- 加载失败不会崩，错误会显示在底部状态栏

---

## 二、接口只有两个类

都在 `app/providers/base.py`。

### `Track`（一条结果）

| 字段 | 说明 |
|---|---|
| `id` | 该音源内的唯一标识 |
| `title` / `artist` / `album` | 显示用 |
| `duration` | 秒，未知填 0（列表会显示 `-`） |
| `provider_id` | 填自己的 `id`，别写错 |
| `url` | **直链**。留空表示「播放/下载时再解析」 |
| `cover` | **本地图片路径**，远程地址无效（见「坑 4」） |
| `extra` | 随便塞，`resolve()` 里取；`headers` 键会被当请求头 |

### `BaseProvider`

| 成员 | 何时调用 | 说明 |
|---|---|---|
| `id` / `name` / `version` | 启动时 | `id` 全局唯一，更新按它比对版本 |
| `supports` | 界面判断能力 | `("search","stream","download","lyric")` 子集 |
| `search(kw, page, limit)` | 搜索时 | 必须实现；`page` 从 1 开始 |
| `resolve(track, quality)` | `track.url` 为空时 | 返回可播放/下载的 URL |
| `lyric(track)` | 切歌时 | 返回 LRC 文本；`supports` 里没有 `lyric` 不会调用 |
| `headers(track)` | 下载时 | 返回请求头（Referer 等） |

**线程模型**：`search` / `resolve` / `lyric` 都在后台线程跑，不会卡界面；
但也意味着**不要在插件里碰 Qt 控件**，并且自己控制超时（建议 `timeout=15`）。

---

## 三、五个容易踩的坑

1. **`track.url` 留空 = 懒解析。** 搜索接口不直接给地址时就这样做，`resolve()` 会被调用来换直链。
   如果搜索就带地址（例如 iTunes 试听），直接填 `url`，`resolve` 可以只是 `return track.url`。
2. **失败要抛 `RuntimeError`，不要返回空串。** 抛出的 message 会**原样**显示给用户：
   `无法播放《歌名》：<你的 message>`。所以只写原因，别重复歌名。
3. **`supports` 控制界面能力。** 不写 `download`，右键菜单里的「下载到本地」会自动禁用；
   不写 `lyric`，就不会去请求歌词。
4. **封面只认本地文件。** `track.cover` 要是磁盘路径。在线封面请自己下载到
   `ctx.cover_dir` 再赋值（`netease.py` 就是这么做的）；赋值发生在 `resolve()` 里也可以，
   播放条会在解析完成后自动刷新一次。
5. **需要 Referer 才能播的源，必须在 `resolve()` 里换成直链。** 因为播放走 Qt，
   Qt 不支持自定义请求头；`headers()` 只在下载时生效。

---

## 四、三步换一个音源

```bash
# 1) 生成骨架（id 用小写英文）
python tools/new_plugin.py mysource "我的音源"

# 2) 改 data/plugins/mysource.py 里的 search() / resolve()

# 3) 不开界面先验证
python tools/probe.py mysource 关键字
```

验证通过后，在程序里「设置 → 重新加载插件」，顶部「音源」下拉就会多一项，
选中即切换（选择会记进 `data/config.json` 的 `current_provider`，下次启动还在）。

**卸载**：删掉 `data/plugins/mysource.py` → 重新加载插件，下拉里就没了。
改成 `_mysource.py` 也能停用（`_` 开头不加载），想恢复再改回来。

---

## 五、完整示例（可跑）

仓库里 `app/providers/_example_itunes.py` 是一个完整可运行的例子：
iTunes 公开搜索 API → 30 秒官方试听片段。

```bash
python tools/new_plugin.py itunes          # 复制到 data/plugins/
python tools/probe.py itunes "michael jackson" --play 3
```

核心部分：

```python
class ITunesPreview(BaseProvider):
    id = "itunes"
    name = "iTunes 试听"
    version = "1.0.0"
    supports = ("search", "stream")        # 试听片段不提供下载

    def search(self, keyword, page=1, limit=30):
        resp = requests.get("https://itunes.apple.com/search", timeout=15, params={
            "term": keyword, "media": "music", "entity": "song",
            "limit": limit, "offset": (page - 1) * limit,
        })
        resp.raise_for_status()
        return [
            Track(
                id=str(it["trackId"]),
                title=it["trackName"],
                artist=it["artistName"],
                album=it.get("collectionName", ""),
                duration=int((it.get("trackTimeMillis") or 0) / 1000),
                provider_id=self.id,
                url=it.get("previewUrl", ""),   # 搜索就有直链
                extra={"art": it.get("artworkUrl100", "")},
            )
            for it in (resp.json().get("results") or []) if it.get("previewUrl")
        ]

    def resolve(self, track, quality="320k"):
        return track.url
```

---

## 六、`tools/probe.py`：写插件时的主力工具

```bash
python tools/probe.py                        # 列出音源 / 能力 / 来源文件（内置还是外部）
python tools/probe.py netease 海屿你          # 搜索 + 解析第 1 条，打印直链和 Content-Type
python tools/probe.py radio jazz --play 4    # 解析后真播 4 秒，验证解码
python tools/probe.py itunes jazz --index 2 --lyric
```

输出会告诉你：搜索耗时、每条结果是否有直链、解析出来的 URL、HTTP 状态与体积、
歌词行数、播放 4 秒后的 `playbackState / position / duration / error`。
接口挂没挂、解析对不对，一眼就能看出来，不用开窗口反复点。

---

## 七、远程更新清单

设置里填清单地址，点「检查更新」：

```json
{
  "plugins": [
    {"id": "mysource", "version": "1.0.1", "url": "https://example.com/mysource.py"}
  ]
}
```

版本比本地新才下载，落到 `data/plugins/<id>.py` 并立刻重载。
所以接口变了只需要发新文件，用户点一下就能修好，不用重装程序。

---

## 八、不写代码：JSON 自定义音源

适合「接口返回 JSON、直链能直接拿到」的站点。入口：**设置 → 添加自定义音源**，三个页签，
点「测试搜索」当场验证，保存后写入 `data/custom_sources/<id>.json` 并热加载。

```json
{
  "id": "radio_diy",
  "name": "我的电台",
  "version": "1.0.0",
  "supports": ["search", "stream"],
  "headers": {"User-Agent": "MusicDesk/1.0", "Referer": "https://example.com/"},
  "search": {
    "url": "https://api.example.com/search?q={kw}&page={page}&limit={limit}",
    "method": "GET",
    "body": "",
    "list_path": "data.songs",
    "duration_unit": "ms",
    "map": {
      "id": "id",
      "title": "name",
      "artist": "artists[0].name",
      "album": "album.name",
      "duration": "duration",
      "cover": "album.picUrl",
      "url": ""
    }
  },
  "stream": {"url": "https://api.example.com/play?id={id}", "check": true},
  "lyric": {"url": "https://api.example.com/lyric?id={id}", "path": "lrc.lyric"}
}
```

| 字段 | 说明 |
|---|---|
| `search.url` | 必填，要有 `{kw}`；还支持 `{page}` `{limit}` `{offset}`，值会做 URL 编码 |
| `search.method` / `body` | POST 时填 `POST` + 请求体模板（自动 JSON 转义） |
| `search.list_path` | 结果数组的位置，支持 `a.b[0].c`；返回本身就是数组则留空 |
| `search.map` | 播放器字段 → 单条结果里的取值路径；`title` 必须有，`url` 填了就不请求 `stream` |
| `search.duration_unit` | `s`（默认）或 `ms` |
| `stream.url` | 播放地址模板，占位符 `{id} {title} {artist} {album}`，也可用 `{raw.xxx}` 取原始字段 |
| `stream.field` | 或者直接指定「结果里就是直链」的字段名 |
| `stream.check` | 默认 `true`：播放前探测地址是不是真音频（防止拿到网页）；直播流建议 `false` |
| `lyric.url` / `lyric.path` | 歌词地址模板 + 文本在返回 JSON 里的路径（返回纯文本就不填 `path`） |
| `headers` | 搜索、解析、下载都会带上的请求头（很多接口必须校验 Referer） |

实测可用的示例：[custom-source-example.json](custom-source-example.json)（radio-browser 公开接口，
搜索 5 条 / 解析出 `audio/mpeg` 直链 / 真播 `PlayingState`）。

**边界**：接口要登录态、加密签名、或直链需要特殊请求头（Qt 播放器不支持自定义 header）时，
JSON 描述做不到——这种必须写 `.py` 插件，在 `resolve()` 里换成可直连的地址。

---

## 九、粘一个地址：JS 脚本音源（洛雪格式）

洛雪音乐（LX Music）的「自定义音源」是一段 `.js`。它和 JSON 描述的差别是**它是代码**，
所以能做 JSON 描述做不到的事：多接口竞速回退、签名加解密、歌词格式转换（KRC→LRC）。

这类脚本只依赖一个全局对象，结构固定：

```js
const { EVENT_NAMES, request, on, send } = globalThis.lx
on(EVENT_NAMES.request, ({ source, action, info }) => { ... })   // 处理 search / musicUrl / lyric
send(EVENT_NAMES.inited, { sources: { kw: { actions: ['musicUrl', 'search'] } } })
```

本程序用内置的 **QuickJS** 把它跑起来，`lx` 的四个能力这样补齐（`app/core/lx_runtime.py`）：

| 脚本用到 | 这里怎么实现 |
|---|---|
| `lx.request(url, opts, cb)` | 转成 Python `requests` 同步发出，回调里回填 `statusCode / headers / body` |
| `lx.on(name, fn)` | 存进表里，等 `call()` 时调用 |
| `lx.send(EVENT_NAMES.inited, data)` | 收集脚本上报的「支持哪些平台、每个平台有哪些动作」 |
| `lx.utils.crypto.md5` | `hashlib`（部分脚本还会用 `randomBytes`） |

**怎么加**

1. 设置 → 音源插件 → 「添加 JS 音源」
2. 粘 `.js` 地址（GitHub raw 直连不通会自动换 `ghproxy.net` / `gh-proxy.com` / jsDelivr 等镜像）
3. 点「下载并读取」——脚本当场试跑，下拉框里会出现它能搜索的平台
4. 选默认平台 / 音质 →「测试搜索」验证 → 保存

脚本**全文缓存在 `data/lx_sources/<id>.json` 里**，所以断网也能用；地址变了就「编辑选中 →
下载并读取 → 保存」，等于更新脚本。

**实测**（`pdone/lx-music-source` 的 feichangdao 脚本，id `lx_feichangdao`）：

- 脚本上报 6 个平台：wy / tx / kw / kg / mg / qs，其中 wy、kw、mg、qs 支持 `search`
- 酷我（kw）搜「告白气球」→ 3 条，解析出 `kw-lw.kuwo.cn` 的 320k mp3，真播 `PlayingState`
- 它的网易云接口（`api.chksz.top`）已经 404 失效——这类聚合脚本的上游随时会挂，
  所以换平台 / 换脚本是常态，不是程序的问题

**为什么还要探测直链**：这类接口经常返回「地址拿到了但已经 403/410」的链接（多为版权限制）。
`resolve()` 会先取 1 个字节试探，失败就抛人话：

> 拿到的直链不可用（HTTP 410），这首可能受版权限制，换一首或换平台

否则 Qt 只会回一句 `Could not open file`，看不出原因。

**边界**：脚本 `resolve()` 返回的地址如果必须带特殊 `Referer`/`Cookie` 才能取流，
Qt 播放器塞不进去——脚本若在返回值里给了 `headers`，程序会记下来给**下载**用，
但**播放**仍可能失败。这种情况只能改编成 `.py` 插件，把地址换成一个能直连的中转。
