"""生成一个音源插件到 data/plugins。

用法：
    python tools/new_plugin.py --list                    # 看可用的示例
    python tools/new_plugin.py mysource "我的音源"        # 从空模板生成
    python tools/new_plugin.py itunes                    # 复制完整可跑的示例
    python tools/new_plugin.py mysource --force          # 覆盖已存在的文件

生成后：程序里「设置 → 重新加载插件」即可看到新音源，不用重启。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import PLUGIN_DIR  # noqa: E402

PROVIDER_DIR = ROOT / "app" / "providers"
TEMPLATE = PROVIDER_DIR / "_template.py"


def examples() -> dict[str, Path]:
    out = {}
    for path in sorted(PROVIDER_DIR.glob("_example_*.py")):
        out[path.stem.replace("_example_", "")] = path
    return out


def from_template(plugin_id: str, name: str) -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    text = text.replace('id = "mysource"', f'id = "{plugin_id}"')
    text = text.replace('name = "我的音源"', f'name = "{name}"')
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description="生成音源插件到 data/plugins")
    ap.add_argument("id", nargs="?", help="插件 id（英文小写，全局唯一）")
    ap.add_argument("name", nargs="?", default="", help="显示名称，省略则用 id")
    ap.add_argument("--list", action="store_true", help="列出可用示例")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的文件")
    args = ap.parse_args()

    pool = examples()
    if args.list:
        print("可用的完整示例：")
        for key, path in pool.items():
            print(f"  {key:10s} ← {path.name}")
        print("（也可以不指定示例，直接生成空模板）")
        return 0

    if not args.id:
        ap.print_help()
        return 1

    plugin_id = args.id.strip()
    if not re.fullmatch(r"[a-z0-9_]+", plugin_id):
        print("id 只能用小写字母 / 数字 / 下划线，例如 mysource")
        return 1

    if plugin_id in pool:
        text = pool[plugin_id].read_text(encoding="utf-8")
        origin = pool[plugin_id].name
    else:
        text = from_template(plugin_id, args.name or plugin_id)
        origin = TEMPLATE.name

    PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    target = PLUGIN_DIR / f"{plugin_id}.py"
    if target.exists() and not args.force:
        print(f"已存在：{target}\n加 --force 覆盖，或换一个 id。")
        return 1
    target.write_text(text, encoding="utf-8")

    print(f"已生成 {target}")
    print(f"  来源：{origin}")
    print("下一步：")
    print("  1) 主程序「设置 → 重新加载插件」，顶部音源下拉里会多一项")
    print(f"  2) 不开界面直接测：python tools/probe.py {plugin_id} 关键字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
