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
