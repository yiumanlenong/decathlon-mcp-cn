"""迪卡侬中国购买记录 MCP server（stdio，只读）。

工具：
- list_orders：查询购买记录（含门店 / 小程序 / 官网来源）
- auth_status：查看登录凭证导入状态（不回显 token 值）

凭证来自用户在自己浏览器登录官网后导出的 localStorage 三件套，
存放在 ~/.decathlon-cn/auth.json（0600），可用环境变量
DECATHLON_AUTH_FILE 覆盖路径。导入方法见 README.md。
"""

from typing import Optional

try:
    from mcp.server.fastmcp import FastMCP as _Server  # mcp 1.x
except ImportError:
    from mcp.server.mcpserver import MCPServer as _Server  # mcp 2.x 改名

from . import client

mcp = _Server("decathlon-mcp-cn")


@mcp.tool()
def list_orders(
    source: str = "all",
    page: Optional[int] = None,
    page_size: int = 12,
    raw: bool = False,
) -> dict:
    """查询迪卡侬中国会员账号的购买记录（只读）。

    参数：
    - source: 订单来源，all=全部、miniprogram=小程序、store=门店、
      online=官网及其他。门店线下消费记录在 store 里。
      天猫/淘宝旗舰店订单不在会员账号里，查不到。
    - page: 页码，从 0 开始；不传则分页拉全量。
    - page_size: 每页条数，官网用 12，更大是否允许未实测。
    - raw: True 时原样返回接口 JSON；False 返回整理后的摘要
      （订单编号、时间、金额、件数、状态、来源、门店、商品清单）。

    需要先导入登录凭证（见 README.md）；未导入或 token 失效且续期
    失败时，返回 error 字段说明导入方法，不会崩溃。
    """
    try:
        orders = client.list_orders(source=source, page=page, page_size=page_size)
    except client.AuthError as e:
        return {"error": str(e)}
    if raw:
        return {"count": len(orders), "orders": orders}
    return {"count": len(orders), "orders": [client.summarize_order(o) for o in orders]}


@mcp.tool()
def auth_status() -> dict:
    """查看迪卡侬登录凭证的导入状态（只读，不回显 token 值）。

    返回是否已导入、凭证文件路径、是否有 refresh_code、
    token_time 以及 token 是否已过期。token 过期不等于不能查：
    list_orders 查询时会自动用 refresh_code 续期一次。
    """
    return client.auth_status()


def main():
    mcp.run()


if __name__ == "__main__":
    main()


@mcp.tool()
def search_products(
    keyword: str,
    page: int = 1,
    page_size: int = 20,
    raw: bool = False,
) -> dict:
    """搜索迪卡侬中国官网在售商品（只读，免登录）。

    参数：
    - keyword: 搜索关键词，如 "袖套"、"MORA"。
    - page: 页码，从 1 开始。
    - page_size: 每页条数，官网用 20。
    - raw: True 时原样返回接口 JSON；False 返回摘要
      （商品名、品牌、现价、原价、货号、标签、详情页链接）。

    注意：官网搜索是模糊匹配，搜不到的词会返回近似商品；
    判断某商品是否在售，要看结果里有没有它本身，
    不能只看 total。搜索结果不含尺码级库存。
    """
    try:
        result = client.search_products(
            keyword=keyword, page=page, page_size=page_size
        )
    except client.AuthError as e:
        return {"error": str(e)}
    if raw:
        return result
    return {
        "keyword": keyword,
        "total": result.get("total"),
        "page": result.get("pageNum"),
        "page_size": result.get("pageSize"),
        "products": [
            client.summarize_product(p) for p in result.get("list") or []
        ],
    }


@mcp.tool()
def get_product(dsm_code: str) -> dict:
    """查官网商品详情（只读，免登录）：颜色、尺码、价格、上下架、线上库存。

    dsm_code 来自 search_products 结果。is_out_of_stock 为 True
    表示线上无货；每个尺码带 online_stock 线上库存数。
    """
    try:
        return client.get_product(dsm_code)
    except client.AuthError as e:
        return {"error": str(e)}


@mcp.tool()
def store_stock(item_code: str, province: str = "广东省", city: str = "深圳市") -> dict:
    """查某 SKU 在指定城市各门店的库存（只读，免登录）。

    item_code 是尺码级货号，来自 get_product 的 sizes。
    返回该城市每家门店的名称、区、地址、库存数。
    """
    try:
        return client.store_stock(item_code, province=province, city=city)
    except client.AuthError as e:
        return {"error": str(e)}


@mcp.tool()
def member_info() -> dict:
    """查会员信息（只读，需已导入登录凭证）。

    返回昵称、会员卡号、手机号、注册时间、喜爱的运动、活力值余额。
    """
    try:
        return client.member_info()
    except client.AuthError as e:
        return {"error": str(e)}


@mcp.tool()
def list_coupons(status: str = "AVAILABLE", page: int = 1, page_size: int = 15) -> dict:
    """查我的优惠券（只读，需已导入登录凭证）。status: AVAILABLE=可用 / USED=已用。"""
    try:
        return client.list_coupons(status=status, page=page, page_size=page_size)
    except client.AuthError as e:
        return {"error": str(e)}


@mcp.tool()
def list_gift_cards(page: int = 1, page_size: int = 12) -> dict:
    """查我的礼品卡（只读，需已导入登录凭证）。"""
    try:
        return client.list_gift_cards(page=page, page_size=page_size)
    except client.AuthError as e:
        return {"error": str(e)}


@mcp.tool()
def list_favorites(page: int = 1, page_size: int = 10) -> dict:
    """查收藏夹（只读，需已导入登录凭证）。"""
    try:
        return client.list_favorites(page=page, page_size=page_size)
    except client.AuthError as e:
        return {"error": str(e)}


@mcp.tool()
def get_order_detail(order_id: str) -> dict:
    """查官网/小程序订单详情（只读，需已导入登录凭证）。

    门店订单没有详情接口，传门店订单号会报错；
    门店订单信息以 list_orders 列表为准。
    """
    try:
        return client.get_order_detail(order_id)
    except client.AuthError as e:
        return {"error": str(e)}
