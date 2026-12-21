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


BFF_HOST = "https://mpm-store.decathlon.com.cn"
SEARCH_PATH = "/wcc_bff/api/v1/search_engine/text"
ANON_TOKEN_PATH = "/facade_identification/connection/api/v1/dcn_cn/anonymous_token"


def fetch_anonymous_token():
    """商品搜索免登录：官网前端用匿名 token 调搜索接口。"""
    import uuid

    headers = {}
    api_key = fetch_api_key()
    if api_key:
        headers["x-api-key"] = api_key
    status, text = http(
        "POST",
        API_HOST + ANON_TOKEN_PATH,
        headers=headers,
        body={"client_name": "DCN", "social_id": str(uuid.uuid4())},
    )
    if status != 200:
        raise AuthError(f"匿名 token 接口返回 {status}：{text[:300]}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise AuthError(f"匿名 token 接口返回非 JSON 内容：{text[:300]}")
    token = (data.get("data") or {}).get("user_token")
    if not token:
        raise AuthError(f"匿名 token 接口返回结构与预期不符：{text[:300]}")
    return token


def search_products(keyword, page=1, page_size=20):
    """按关键词搜索官网在售商品（免登录，只读）。

    返回接口 data 原始结构：total / pageNum / pageSize / list，
    list 每项含 dsmTitle、brandDisplayName、price、dsmCode 等。
    注意：搜索是模糊匹配，搜不到的词会返回近似结果，
    判断某商品是否在售要看 list 里有没有它本身。
    """
    token = fetch_anonymous_token()
    headers = {"Authorization": f"Bearer {token}"}
    api_key = fetch_api_key()
    if api_key:
        headers["x-api-key"] = api_key
    status, text = http(
        "POST",
        BFF_HOST + SEARCH_PATH,
        headers=headers,
        body={
            "filters": [],
            "pageNum": page,
            "pageSize": page_size,
            "sort": "default",
            "text": keyword,
        },
    )
    if status != 200:
        raise AuthError(f"商品搜索接口返回 {status}：{text[:300]}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise AuthError(f"商品搜索接口返回非 JSON 内容：{text[:300]}")
    result = data.get("data") or data
    if not isinstance(result, dict) or "list" not in result:
        raise AuthError(f"商品搜索接口返回结构与预期不符：{text[:1000]}")
    return result


def summarize_product(product):
    price = product.get("price") or {}
    return {
        "name": product.get("dsmTitle"),
        "brand": product.get("brandDisplayName"),
        "price": price.get("activePrice"),
        "list_price": price.get("listPrice"),
        "dsm_code": product.get("dsmCode"),
        "model_code": product.get("modelCode"),
        "item_code": product.get("randomItemCode"),
        "label": (product.get("label") or {}).get("text"),
        "url": (
            "https://www.decathlon.com.cn/product-detail?dsm_code="
            + str(product.get("dsmCode"))
            + "&model_code="
            + str(product.get("modelCode"))
            if product.get("dsmCode")
            else None
        ),
    }


def _authed_http(method, url, body=None):
    """带登录 token 的请求，401/403 时续期一次重试。"""
    auth = load_auth()
    for attempt in range(2):
        headers = {"Authorization": f"Bearer {auth['token']}"}
        api_key = fetch_api_key()
        if api_key:
            headers["x-api-key"] = api_key
        status, text = http(method, url, headers=headers, body=body)
        if status in (401, 403) and attempt == 0:
            new_auth = refresh_token(auth)
            if new_auth:
                auth = new_auth
                continue
        return status, text
    return status, text


def _parse_json(status, text, what):
    if status != 200:
        raise AuthError(f"{what}接口返回 {status}：{text[:300]}")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise AuthError(f"{what}接口返回非 JSON 内容：{text[:300]}")


def get_product(dsm_code):
    """商品详情（免登录）：颜色/尺码/价格/上下架/线上库存。

    接口：GET mpm-store.../wcc_bff/api/v1/product/data?dsm_code=
    线上库存另调 facade_order/api/v4/stock/online_stocks。
    """
    token = fetch_anonymous_token()
    headers = {"Authorization": f"Bearer {token}"}
    api_key = fetch_api_key()
    if api_key:
        headers["x-api-key"] = api_key
    status, text = http(
        "GET",
        BFF_HOST + "/wcc_bff/api/v1/product/data?dsm_code=" + str(dsm_code),
        headers=headers,
    )
    data = _parse_json(status, text, "商品详情")
    dsm = (data.get("data") or {}).get("dsm")
    if not dsm:
        raise AuthError(f"商品详情接口返回结构与预期不符：{text[:500]}")
    item_codes = [
        item["item_code"]
        for model in dsm.get("models") or []
        for item in model.get("items") or []
        if item.get("item_code")
    ]
    stocks = {}
    if item_codes:
        status, text = http(
            "GET",
            API_HOST
            + "/facade_order/api/v4/stock/online_stocks?item_codes="
            + ",".join(item_codes)
            + "&province=&city=",
            headers=headers,
        )
        if status == 200:
            try:
                for row in json.loads(text).get("data") or []:
                    stocks[row.get("item_code")] = row.get("quantity")
            except json.JSONDecodeError:
                pass
    models = []
    for model in dsm.get("models") or []:
        models.append(
            {
                "color": model.get("color_label"),
                "model_code": model.get("model_code"),
                "sale_state": model.get("sale_state"),
                "price": (model.get("price") or {}).get("active_price"),
                "list_price": (model.get("price") or {}).get("list_price"),
                "sizes": [
                    {
                        "size": item.get("size_label") or item.get("size"),
                        "item_code": item.get("item_code"),
                        "price": (item.get("price") or {}).get("active_price"),
                        "online_stock": stocks.get(item.get("item_code")),
                    }
                    for item in model.get("items") or []
                ],
            }
        )
    return {
        "dsm_code": dsm.get("dsm_code"),
        "name": (dsm.get("models") or [{}])[0].get("web_label"),
        "brand": dsm.get("brand_display_name"),
        "family": dsm.get("family"),
        "price": dsm.get("price"),
        "is_out_of_stock": dsm.get("is_out_of_stock"),
        "catch_line": dsm.get("catch_line"),
        "designed_for": dsm.get("designed_for"),
        "models": models,
        "url": "https://www.decathlon.com.cn/product-detail?dsm_code="
        + str(dsm.get("dsm_code")),
    }


def store_stock(item_code, province="广东省", city="深圳市"):
    """门店库存（免登录）：某 SKU 在指定城市各门店的库存。

    接口：POST facade_order/api/v2/store_stocks
    body {"deal_outline":{"item_list":[{"item_code":...}]},
          "shipping_outline":{"province":...,"city":...}}
    """
    token = fetch_anonymous_token()
    headers = {"Authorization": f"Bearer {token}"}
    api_key = fetch_api_key()
    if api_key:
        headers["x-api-key"] = api_key
    status, text = http(
        "POST",
        API_HOST + "/facade_order/api/v2/store_stocks",
        headers=headers,
        body={
            "deal_outline": {"item_list": [{"item_code": str(item_code)}]},
            "shipping_outline": {"province": province, "city": city},
        },
    )
    data = _parse_json(status, text, "门店库存")
    stores = data.get("data") or []
    return {
        "item_code": str(item_code),
        "province": province,
        "city": city,
        "stores": [
            {
                "store_name": s.get("store_name"),
                "district": s.get("district"),
                "address": s.get("ship_area"),
                "stock": s.get("item_stock"),
            }
            for s in stores
        ],
    }


def _fetch_frontend_config():
    """从官网 JS 动态读取前端公开配置（apiKey、会员加密密钥等）。"""
    status, html = http("GET", HOME_URL, headers={"User-Agent": "python-urllib"})
    if status != 200:
        return {}
    m = re.search(r"/_nuxt/pages/app/app\.[0-9a-f]+\.js", html)
    if not m:
        return {}
    status, js = http(
        "GET",
        "https://www.decathlon.com.cn" + m.group(0),
        headers={"User-Agent": "python-urllib"},
    )
    if status != 200:
        return {}
    config = {}
    for name in ("apiKey", "membershipEncryptionSecret"):
        m = re.search(name + r'\s*:\s*"([^"]+)"', js)
        if m:
            config[name] = m.group(1)
    m = re.search(r'iv:[^,]*parse\("([^"]+)"\)', js)
    if m:
        config["membership_iv"] = m.group(1)
    return config


def member_info():
    """会员信息（需登录）：昵称、会员卡号、活力值余额等。

    person_info 接口返回 AES-CBC 加密的 data，密钥与 IV 都是
    官网前端公开配置，运行时从官网 JS 动态读取后解密。
    解密需要 cryptography 包（mcp 依赖链通常已带）。
    活力值另调 facade_benefits/api/v2/energy_point/accounts。
    """
    status, text = _authed_http(
        "GET",
        API_HOST
        + "/facade_identification/connection/encr/api/v1/person_info"
        + "?client_name=DCN&optional_infos=ALL",
    )
    data = _parse_json(status, text, "会员信息")
    encrypted = data.get("data")
    if not isinstance(encrypted, str):
        raise AuthError(f"会员信息接口返回结构与预期不符：{text[:300]}")
    config = _fetch_frontend_config()
    secret = config.get("membershipEncryptionSecret")
    iv = config.get("membership_iv")
    if not secret or not iv:
        raise AuthError("未能从官网 JS 读取会员加密配置，官网可能已改版。")
    try:
        from cryptography.hazmat.primitives.ciphers import (
            Cipher,
            algorithms,
            modes,
        )
    except ImportError:
        raise AuthError(
            "解密会员信息需要 cryptography 包，请 pip install cryptography。"
        )
    import base64

    ciphertext = base64.b64decode(encrypted)
    decryptor = Cipher(
        algorithms.AES(secret.encode()), modes.CBC(iv.encode())
    ).decryptor()
    plain = decryptor.update(ciphertext) + decryptor.finalize()
    plain = plain[: -plain[-1]]  # 去 PKCS7 填充
    info = json.loads(plain).get("data") or {}
    result = {
        "nick_name": info.get("nick_name"),
        "name": (info.get("last_name") or "") + (info.get("first_name") or ""),
        "card_number": info.get("card_number"),
        "mobile": info.get("mobile"),
        "creation_date": info.get("creation_date"),
        "favorite_store_id": info.get("favorite_store"),
        "favorite_sports": [
            s.get("sport_name") for s in info.get("favorite_sports") or []
        ],
        "energy_point_balance": None,
    }
    if info.get("card_number"):
        status, text = _authed_http(
            "GET",
            API_HOST
            + "/facade_benefits/api/v2/energy_point/accounts?card_number="
            + str(info["card_number"])
            + "&client_name=DCN",
        )
        if status == 200:
            try:
                result["energy_point_balance"] = (
                    json.loads(text).get("data") or {}
                ).get("point_balance")
            except json.JSONDecodeError:
                pass
    return result


def list_coupons(status="AVAILABLE", page=1, page_size=15):
    """我的优惠券（需登录）。status: AVAILABLE / USED。"""
    url = (
        BFF_HOST
        + "/wcc_bff/api/v1/easy/promotion/coupons?coupon_type=ALL&status="
        + status
        + f"&page_offset={page}&page_limit={page_size}"
    )
    http_status, text = _authed_http("GET", url)
    data = _parse_json(http_status, text, "优惠券")
    result = data.get("data") or {}
    return {
        "status": status,
        "total_count": result.get("total_count"),
        "coupons": result.get("coupons") or [],
    }


def list_gift_cards(page=1, page_size=12):
    """我的礼品卡（需登录）。"""
    url = (
        API_HOST
        + f"/workshop/gift-card/gift_cards?queryStatus=1&page={page}&size={page_size}"
    )
    status, text = _authed_http("GET", url)
    data = _parse_json(status, text, "礼品卡")
    result = data.get("data") or {}
    return {"total": result.get("total"), "gift_cards": result.get("list") or []}


def list_favorites(page=1, page_size=10):
    """收藏夹（需登录）。"""
    url = (
        BFF_HOST
        + f"/wcc_bff/api/v1/wish/list/items?page_offset={page}&page_limit={page_size}"
    )
    status, text = _authed_http("GET", url)
    data = _parse_json(status, text, "收藏夹")
    result = data.get("data") or {}
    return {
        "total_count": result.get("total_count"),
        "favorites": result.get("data") or [],
    }


def get_order_detail(order_id):
    """官网/小程序订单详情（需登录）。

    接口：GET mpm-store.../wcc_bff/api/v1/wechat/order/v4/details/?dkt_order_id=
    门店订单没有详情接口，传门店订单号会返回 500；
    门店订单的全部信息都在 list_orders 列表里。
    """
    url = (
        BFF_HOST
        + "/wcc_bff/api/v1/wechat/order/v4/details/?dkt_order_id="
        + str(order_id)
    )
    status, text = _authed_http("GET", url)
    if status != 200:
        raise AuthError(
            f"订单详情接口返回 {status}：{text[:300]}。"
            "门店订单无详情接口，信息以 list_orders 列表为准；"
            "此接口只适用于官网/小程序订单。"
        )
    return _parse_json(status, text, "订单详情")
