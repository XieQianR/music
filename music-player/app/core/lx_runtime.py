"""洛雪（LX Music）格式的 JS 自定义音源运行器。

LX 音源脚本是一段跑在沙箱里的 JS，只依赖一个全局对象 `globalThis.lx`：

    const { EVENT_NAMES, request, on, send } = globalThis.lx
    on(EVENT_NAMES.request, ({ source, action, info }) => { ... })
    send(EVENT_NAMES.inited, { sources: { wy: {...} } })

这里用内置的 QuickJS 执行脚本，把 `lx` 的四个能力补上：

    on / send      —— 收集脚本注册的处理函数和它上报的音源清单
    request        —— 转到 Python 的 requests 同步发出去，再回调给 JS
    EVENT_NAMES    —— 两个字符串常量

JS 里 await 一个已经 resolve 的 Promise 依然要过一遍微任务队列，
所以调用完处理函数后要靠 Context.execute_pending_job() 把队列抽干。
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Dict, Optional

import requests

# 注入到脚本之前的环境垫片。只依赖两个宿主函数：__host_http / __host_send
_BOOTSTRAP = r"""
var __handlers = Object.create(null);
var __inited = null;
var __logs = [];
var __slot = { done: true, ok: false, value: null, error: 'not started' };
var __hdr = null;
var __timeout = 30;

function __resetLogs() { var a = __logs; __logs = []; return a }

globalThis.console = {
  log: function () { __logs.push(Array.prototype.join.call(arguments, ' ')) },
  info: function () { __logs.push(Array.prototype.join.call(arguments, ' ')) },
  warn: function () { __logs.push('[warn] ' + Array.prototype.join.call(arguments, ' ')) },
  error: function () { __logs.push('[error] ' + Array.prototype.join.call(arguments, ' ')) },
  debug: function () {},
};

globalThis.setTimeout = function (fn) { try { fn() } catch (e) {} return 0 };
globalThis.clearTimeout = function () {};

globalThis.lx = {
  EVENT_NAMES: { request: 'request', inited: 'inited', updateAlert: 'updateAlert' },
  env: 'desktop',
  version: '2.0.0',
  on: function (name, fn) { __handlers[name] = fn },
  send: function (name, data) {
    if (name === 'inited') __inited = data;
    try { __host_send(name, JSON.stringify(data === undefined ? null : data)) } catch (e) {}
  },
  request: function (url, options, callback) {
    options = options || {};
    var raw;
    try {
      raw = __host_http(String(url), JSON.stringify({
        method: options.method || 'GET',
        headers: options.headers || {},
        body: options.body === undefined ? null : options.body,
        form: options.form === undefined ? null : options.form,
        formData: options.formData === undefined ? null : options.formData,
        timeout: options.timeout || __timeout,
      }));
    } catch (e) {
      callback(new Error('请求异常: ' + e), null);
      return;
    }
    var res;
    try { res = JSON.parse(raw) } catch (e) {
      callback(new Error('宿主返回异常'), null); return;
    }
    if (res && res.error) { callback(new Error(res.error), null); return }
    callback(null, {
      statusCode: res.status || 0,
      statusMessage: res.statusText || '',
      headers: res.headers || {},
      body: res.body,
      bytes: res.bytes || 0,
      raw: res.body,
    });
  },
  utils: {
    buffer: {
      from: function (v) { return v },
      bufToString: function (v) { return String(v) },
    },
    crypto: {
      md5: function (s) { return __host_md5(String(s)) },
      randomBytes: function (n) { return __host_random(n) },
    },
  },
};

/* 调用脚本注册的 request 处理函数。异步的走 Promise，同步的直接取返回值。 */
function __lx_start(action, source, infoJson) {
  __slot = { done: false, ok: false, value: null, error: null };
  if (!__handlers['request']) {
    __slot = { done: true, ok: false, value: null, error: '脚本没有注册 request 处理函数' };
    return;
  }
  try {
    var ret = __handlers['request']({ source: source, action: action, info: JSON.parse(infoJson) });
    if (ret && typeof ret.then === 'function') {
      ret.then(
        function (v) { __slot = { done: true, ok: true, value: v === undefined ? null : v, error: null } },
        function (e) { __slot = { done: true, ok: false, value: null, error: String((e && e.message) || e) } }
      );
    } else {
      __slot = { done: true, ok: true, value: ret === undefined ? null : ret, error: null };
    }
  } catch (e) {
    __slot = { done: true, ok: false, value: null, error: String((e && e.message) || e) };
  }
}

function __lx_slot_done() { return __slot.done === true }
function __lx_slot_json() { return JSON.stringify(__slot) }
function __lx_inited_json() { return JSON.stringify(__inited) }
"""


class LxError(RuntimeError):
    pass


class LxScriptSource:
    """把一段 LX 音源脚本跑起来，暴露 sources 清单和 call()。"""

    def __init__(self, script: str, name: str = ""):
        import quickjs  # 局部导入：只有用 JS 音源时才需要这个依赖

        self.name = name
        self.ctx = quickjs.Context()
        # 注意：一旦 set_time_limit，QuickJS 就不允许再回调进 Python（宿主函数会报
        # InternalError: Can not call into Python with a time limit set），所以这里不设。
        self.ctx.add_callable("__host_http", self._host_http)
        self.ctx.add_callable("__host_send", self._host_send)
        self.ctx.add_callable("__host_md5", self._host_md5)
        self.ctx.add_callable("__host_random", self._host_random)
        self._sends: list[tuple[str, Any]] = []
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        })
        self._inited: Dict[str, Any] = {}
        self._lock = threading.Lock()

        self.ctx.eval(_BOOTSTRAP)
        self.ctx.eval(script)
        self._drain_jobs()
        self._inited = json.loads(self.ctx.eval("__lx_inited_json()") or "null") or {}

    # ---------- 宿主函数 ----------
    def _host_send(self, name: str, payload: str) -> None:
        try:
            data = json.loads(payload)
        except Exception:
            data = payload
        self._sends.append((name, data))
        if name == "inited" and isinstance(data, dict):
            self._inited = data

    def _host_http(self, url: str, options: str) -> str:
        try:
            opt = json.loads(options or "{}")
        except Exception:
            opt = {}
        method = str(opt.get("method") or "GET").upper()
        headers = opt.get("headers") or {}
        timeout = opt.get("timeout") or 15000
        try:
            timeout = max(3.0, min(float(timeout) / 1000.0, 60.0))
        except Exception:
            timeout = 15.0
        try:
            kwargs: Dict[str, Any] = {"headers": headers, "timeout": timeout}
            if opt.get("body") is not None:
                kwargs["data"] = opt["body"]
            elif opt.get("form") is not None:
                kwargs["data"] = opt["form"]
            elif opt.get("formData") is not None:
                kwargs["data"] = opt["formData"]
            resp = self._session.request(method, url, allow_redirects=True, **kwargs)
            body = resp.text
            return json.dumps({
                "status": resp.status_code,
                "statusText": resp.reason or "",
                "headers": dict(resp.headers),
                "body": body,
                "bytes": len(resp.content),
            }, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)

    @staticmethod
    def _host_md5(text: str) -> str:
        import hashlib
        return hashlib.md5(text.encode("utf-8", "ignore")).hexdigest()

    @staticmethod
    def _host_random(n) -> str:
        import os
        try:
            n = int(n)
        except Exception:
            n = 16
        return os.urandom(max(1, min(n, 256))).hex()

    # ---------- 内部 ----------
    def _drain_jobs(self, rounds: int = 200) -> None:
        for _ in range(rounds):
            try:
                self.ctx.execute_pending_job()
            except Exception:
                break

    @property
    def sources(self) -> Dict[str, dict]:
        return dict(self._inited.get("sources") or {})

    @property
    def qualitys(self) -> list:
        q = self._inited.get("qualitys")
        return list(q) if isinstance(q, list) else []

    def logs(self) -> list[str]:
        try:
            return list(json.loads(self.ctx.eval("JSON.stringify(__resetLogs())") or "[]"))
        except Exception:
            return []

    def call(self, action: str, source: str, info: Dict[str, Any], timeout: float = 25.0) -> Any:
        """调用脚本的 request 处理函数，同步拿结果。抛 LxError 表示失败。"""
        with self._lock:
            self.ctx.eval("__resetLogs()")
            self.ctx.eval(f"__lx_start({json.dumps(action)}, {json.dumps(source)}, "
                          f"{json.dumps(json.dumps(info, ensure_ascii=False))})")
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.ctx.eval("__lx_slot_done()") is True:
                    break
                try:
                    self.ctx.execute_pending_job()
                except Exception:
                    break
            slot = json.loads(self.ctx.eval("__lx_slot_json()") or "{}")
            if not slot.get("done"):
                raise LxError(f"脚本超时（{action}）")
            if not slot.get("ok"):
                raise LxError(slot.get("error") or f"{action} 失败")
            return slot.get("value")
