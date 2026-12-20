#!/usr/bin/env python3
"""导入迪卡侬中国官网登录凭证（独立脚本，不依赖安装本包）。

从 stdin 或文件读取用户在自己浏览器导出的 localStorage JSON
（含 token / refresh_code / token_time），校验后写入凭证文件
（默认 ~/.decathlon-cn/auth.json，权限 0600，
可用环境变量 DECATHLON_AUTH_FILE 覆盖路径）。不回显 token 值。

用法：
  python3 scripts/import_auth.py < 导出的文件.json
  python3 scripts/import_auth.py 导出的文件.json
"""

import json
import os
import sys


def auth_path():
    return os.path.expanduser(
        os.environ.get("DECATHLON_AUTH_FILE") or "~/.decathlon-cn/auth.json"
    )


def main():
    if len(sys.argv) > 1:
        try:
            with open(sys.argv[1], encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            sys.exit(f"读取文件失败：{e}")
    else:
        text = sys.stdin.read()

    text = text.strip()
    if not text:
        sys.exit("没有读到内容。请把导出的 JSON 通过文件或 stdin 传入。")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        sys.exit(f"内容不是合法 JSON：{e}")

    if not isinstance(data, dict):
        sys.exit("JSON 应为对象，含 token / refresh_code / token_time 字段。")
    token = data.get("token")
    if not token or not isinstance(token, str):
        sys.exit("缺少 token 字段（或为空）。请确认在已登录的官网页面导出的 localStorage。")
    refresh_code = data.get("refresh_code")
    if not refresh_code:
        print(
            "警告：没有 refresh_code，token 过期后无法自动续期，需重新登录导出。",
            file=sys.stderr,
        )

    auth = {
        "token": token,
        "refresh_code": refresh_code,
        "token_time": data.get("token_time"),
    }
    path = auth_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(auth, f, ensure_ascii=False)
    os.chmod(path, 0o600)
    print(
        f"已写入 {path}（权限 0600）。"
        f"token 长度 {len(token)}，refresh_code {'有' if refresh_code else '无'}。"
    )


if __name__ == "__main__":
    main()
