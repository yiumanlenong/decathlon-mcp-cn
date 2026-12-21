"""迪卡侬中国订单接口只读客户端。

登录态不在 cookie 里，在官网浏览器 localStorage 三件套：
token（user_token）、refresh_code、token_time。用户在自己浏览器
登录后导出，存到本机凭证文件（默认 ~/.decathlon-cn/auth.json，
权限 0600，可用环境变量 DECATHLON_AUTH_FILE 覆盖路径）。

全程只读：唯一非 GET 请求是 token 过期时的 refresh_token 续期。
不实现发验证码登录（每步都要过滑块，须用户本人处理）。
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

API_HOST = "https://api-cn-ali.decathlon.com.cn"
ORDERS_PATH = "/facade_order/api/v4/orders"
REFRESH_PATH = "/facade_identification/connection/api/v1/dcn_cn/refresh_token"
HOME_URL = "https://www.decathlon.com.cn/"

SOURCE_MAP = {
    "all": "",
    "miniprogram": "MPMSTORE",
    "store": "PHYSICAL",
    "online": "DIGITAL",
    "全部": "",
    "小程序": "MPMSTORE",
    "门店": "PHYSICAL",
    "官网": "DIGITAL",
    "": "",
    "MPMSTORE": "MPMSTORE",
    "PHYSICAL": "PHYSICAL",
    "DIGITAL": "DIGITAL",
}
SOURCE_LABEL = {"": "全部", "MPMSTORE": "小程序", "PHYSICAL": "门店", "DIGITAL": "官网及其他"}

CONSOLE_SNIPPET = (
    "copy(JSON.stringify({token:localStorage.token,"
    "refresh_code:localStorage.refresh_code,token_time:localStorage.token_time}))"
)


def auth_path():
    return os.path.expanduser(
        os.environ.get("DECATHLON_AUTH_FILE") or "~/.decathlon-cn/auth.json"
    )


def import_hint():
    return (
        f"未找到登录凭证文件 {auth_path()}。\n"
        "请先在自己电脑的 Chrome 登录迪卡侬中国官网（手机号验证码），"
        "然后在官网页面按 F12 打开控制台，运行：\n"
        f"  {CONSOLE_SNIPPET}\n"
        "把剪贴板内容存成文件后导入：\n"
        "  python3 scripts/import_auth.py < 导出的文件.json\n"
        "详见 README.md。"
    )


class AuthError(Exception):
    """凭证缺失、失效或续期失败。"""


def load_auth():
    path = auth_path()
    if not os.path.exists(path):
        raise AuthError(import_hint())
    try:
        with open(path, encoding="utf-8") as f:
            auth = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise AuthError(f"凭证文件 {path} 读取失败：{e}。请重新导入（见 README.md）。")
    if not auth.get("token"):
        raise AuthError(f"凭证文件 {path} 缺少 token 字段。请重新导入（见 README.md）。")
    return auth


def save_auth(auth):
    path = auth_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(auth, f, ensure_ascii=False)
    os.chmod(path, 0o600)


def auth_status():
    """只报导入状态，不回显 token 值。"""
    path = auth_path()
    if not os.path.exists(path):
        return {"imported": False, "auth_file": path, "hint": import_hint()}
    try:
        with open(path, encoding="utf-8") as f:
            auth = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return {"imported": False, "auth_file": path, "error": f"凭证文件读取失败：{e}"}
    token_time = auth.get("token_time")
    expired = None
    if token_time is not None:
        try:
            ts = float(token_time)
            # token_time 可能是秒或毫秒时间戳
            if ts > 1e12:
                ts /= 1000
            expired = ts < time.time()
        except (TypeError, ValueError):
            expired = None
    return {
        "imported": bool(auth.get("token")),
        "auth_file": path,
        "has_refresh_code": bool(auth.get("refresh_code")),
        "token_time": token_time,
        "token_expired": expired,
        "note": "token 过期不等于不能查：查询时会自动用 refresh_code 续期一次。",
    }


def http(method, url, headers=None, body=None, timeout=30):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")


_api_key_cache = None


def fetch_api_key():
    """x-api-key 是前端公开配置，动态从官网 JS 读取，不硬编码。"""
    global _api_key_cache
    if _api_key_cache:
        return _api_key_cache
    # 不带浏览器 UA 时官网页面更稳定（网宿 FEC 反爬对浏览器 UA 更敏感）
    status, html = http("GET", HOME_URL, headers={"User-Agent": "python-urllib"})
    if status != 200:
        return None
    m = re.search(r'/_nuxt/pages/app/app\.[0-9a-f]+\.js', html)
    if not m:
        return None
    status, js = http(
        "GET",
        "https://www.decathlon.com.cn" + m.group(0),
        headers={"User-Agent": "python-urllib"},
    )
    if status != 200:
        return None
    m = re.search(r'apiKey\s*:\s*"([^"]+)"', js)
    if not m:
        return None
    _api_key_cache = m.group(1)
    return _api_key_cache


def refresh_token(auth):
    """尝试用 refresh_code 续期一次。成功回写凭证并返回新 auth，失败返回 None。"""
    if not auth.get("refresh_code"):
        return None
    headers = {}
    api_key = fetch_api_key()
    if api_key:
        headers["x-api-key"] = api_key
    status, text = http(
        "PUT",
        API_HOST + REFRESH_PATH,
        headers=headers,
        body={"user_token": auth["token"], "refresh_code": auth["refresh_code"]},
    )
    if status != 200:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    # 实测返回结构：{"code":"I05-1001","data":{"user_token":...,"refresh_code":...}}
    if isinstance(data.get("data"), dict):
        data = data["data"]
    new_token = data.get("user_token") or data.get("token")
    if not new_token:
        return None
    auth = dict(auth)
    auth["token"] = new_token
    if data.get("refresh_code"):
        auth["refresh_code"] = data["refresh_code"]
    save_auth(auth)
    return auth


def fetch_orders_page(auth, page, page_size, source):
    params = {"page": page, "page_size": page_size, "source": source}
    if source == "MPMSTORE":
        params["status"] = (
            "CREATED,VALIDATED,PARTIALLY_SHIPPED,SHIPPED,"
            "COMPLETED,PENDING_CANCELLATION,CANCELLED"
        )
    else:
        params["status"] = ""
    url = API_HOST + ORDERS_PATH + "?" + urllib.parse.urlencode(params)
    return http("GET", url, headers={"Authorization": f"Bearer {auth['token']}"})


def list_orders(source="all", page=None, page_size=12):
    """查询购买记录。

    source: all / miniprogram / store / online（也接受中文和接口原值）。
    page: None 表示分页拉全量；给定页码（从 0 开始）只拉该页。
    返回订单 dict 列表（接口原始结构）。
    """
    if source not in SOURCE_MAP:
        raise AuthError(
            f"source 取值不合法：{source!r}。"
            "可用 all（全部）/ miniprogram（小程序）/ store（门店）/ online（官网及其他）。"
        )
    src = SOURCE_MAP[source]
    auth = load_auth()
    orders = []
    current = 0 if page is None else page
    refreshed = False
    while True:
        status, text = fetch_orders_page(auth, current, page_size, src)
        if status in (401, 403):
            if not refreshed:
                refreshed = True
                new_auth = refresh_token(auth)
                if new_auth:
                    auth = new_auth
                    continue
            raise AuthError(
                f"订单接口返回 {status}，token 已失效且续期失败。"
                "请重新在浏览器登录官网并导出导入（见 README.md）。"
            )
        if status != 200:
            raise AuthError(f"订单接口返回 {status}：{text[:300]}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise AuthError(f"订单接口返回非 JSON 内容：{text[:300]}")
        batch = data.get("orders") or (data.get("data") or {}).get("orders")
        if batch is None:
            raise AuthError(
                f"订单接口返回结构与预期不符（无 orders 字段），原样透传：{text[:1000]}"
            )
        orders.extend(batch)
        if page is not None or len(batch) < page_size:
            break
        current += 1
    return orders


def _first(order, *keys):
    for k in keys:
        v = order.get(k)
        if v not in (None, ""):
            return v
    return None


def summarize_order(order):
    """把接口原始订单整理成易读摘要。字段名部分来自前端 JS 推断。"""
    items = order.get("order_items") or order.get("items") or []
    qty = _first(order, "total_item_quantity")
    if qty is None and items:
        qty = sum(int(i.get("quantity") or i.get("purchase_quantity") or 0) for i in items)
    store = _first(order, "store_name", "shop_name", "store")
    if isinstance(store, dict):
        store = store.get("name") or store.get("store_name")
    summary_items = []
    for item in items:
        price = None
        ip = item.get("item_price")
        if isinstance(ip, dict):
            price = ip.get("active_price") or ip.get("list_price")
        if price is None:
            price = _first(item, "sale_price", "unit_price", "price", "active_price")
        summary_items.append(
            {
                "name": _first(item, "display_name", "item_name", "name", "product_name"),
                "quantity": item.get("quantity") or item.get("purchase_quantity") or 1,
                "price": price,
                "item_code": item.get("item_code"),
            }
        )
    source = order.get("source") or ""
    return {
        "order_id": _first(order, "order_id"),
        "created_time": _first(order, "created_time", "create_time", "order_time"),
        "amount": _first(order, "actual_amount", "amount", "total_amount", "pay_amount"),
        "item_quantity": qty,
        "status": _first(order, "status", "order_status"),
        "source": SOURCE_LABEL.get(source, source or None),
        "store_name": store,
        "items": summary_items,
    }
