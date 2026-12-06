"""把 Qt 内置 ffmpeg 的日志压到「警告及以上」。

Qt 的 ffmpeg 后端每打开一个文件就会把流信息（`Input #0, mp3, from '...'`、
编码器参数、音频流参数）直接写到 stderr，用 PyCharm 调试时控制台会被刷满。

这些信息是 libavformat 的 AV_LOG_INFO / AV_LOG_VERBOSE 级输出，等级由 avutil 的
全局变量控制。Qt 不会去改这个等级，所以只要在 Qt 加载多媒体后端之前，
用 ctypes 调一次 `av_log_set_level(AV_LOG_WARNING)`，INFO/VERBOSE 就全部消失，
**警告（AV_LOG_WARNING）和错误（AV_LOG_ERROR）仍然保留**。

注意：剩下的 `[av1_mf] could not find any MFT` 之类本身就是 WARNING 级，
属于「Windows 找不到 AV1/H.264 硬件编码器」的正常提示，与本程序无关，保留即可。
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

AV_LOG_ERROR = 16
AV_LOG_WARNING = 24
AV_LOG_INFO = 32
AV_LOG_VERBOSE = 40

_PATTERNS = {
    "win32": ("avutil-*.dll",),
    "darwin": ("libavutil.*.dylib",),
}.get(sys.platform, ("libavutil.so*", "libavutil-*.so*"))


def _avutil_path() -> Path | None:
    try:
        import PySide6
    except ImportError:
        return None
    base = Path(PySide6.__file__).resolve().parent
    for pattern in _PATTERNS:
        found = sorted(base.glob(pattern))
        if found:
            return found[0]
    return None


def tame_ffmpeg_logs(level: int = AV_LOG_WARNING) -> bool:
    """设置 ffmpeg 全局日志等级。成功返回 True，任何失败都静默返回 False。"""
    path = _avutil_path()
    if path is None:
        return False
    try:
        lib = ctypes.CDLL(str(path))
        lib.av_log_set_level(ctypes.c_int(level))
        return True
    except Exception:
        return False


if __name__ == "__main__":
    print("avutil:", _avutil_path())
    print("ok:", tame_ffmpeg_logs())
