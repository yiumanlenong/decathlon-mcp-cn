# decathlon-mcp-cn

迪卡侬中国只读 MCP server（非官方）。让 AI 助手查你自己迪卡侬会员账号的购买记录，含**门店线下消费**、小程序、官网三个来源；也能免登录搜索官网在售商品。

## 工具

| 工具 | 说明 |
| --- | --- |
| `list_orders` | 查询购买记录。参数：`source`（`all`=全部 / `miniprogram`=小程序 / `store`=门店 / `online`=官网及其他）、`page`（页码从 0 开始，不传则拉全量）、`page_size`（默认 12）、`raw`（是否原样返回接口 JSON） |
| `auth_status` | 查看登录凭证导入状态：是否已导入、是否有 refresh_code、token_time、是否过期。不回显 token 值 |
| `get_product` | 商品详情（免登录）：颜色、尺码、价格、上下架、线上库存。参数 `dsm_code` |
| `store_stock` | 门店库存（免登录）：某 SKU 在指定城市各门店库存。参数 `item_code`、`province`、`city` |
| `member_info` | 会员信息：昵称、会员卡号、活力值余额（需登录凭证） |
| `list_coupons` | 我的优惠券（需登录凭证）。`status=AVAILABLE/USED` |
| `list_gift_cards` | 我的礼品卡（需登录凭证） |
| `list_favorites` | 收藏夹（需登录凭证） |
| `get_order_detail` | 官网/小程序订单详情（需登录凭证）。门店订单无详情接口，信息在 `list_orders` 列表里 |
| `search_products` | 搜索官网在售商品（免登录）。参数：`keyword`、`page`（从 1 开始）、`page_size`（默认 20）、`raw`。返回商品名、品牌、现价/原价、货号、标签、详情页链接。官网搜索是模糊匹配，搜不到的词会返回近似商品，判断是否在售要看结果里有没有它本身 |

天猫/淘宝旗舰店订单不在迪卡侬会员账号里，查不到，属正常。

## 原理

迪卡侬中国官网（decathlon.com.cn）只有手机号验证码登录，登录态不在 cookie 里，在浏览器 localStorage 三件套：

- `token`：user_token 本体
- `refresh_code`：续期用
- `token_time`：过期时间戳（登录时约 +10 分钟，官网页面靠定时续期）

用户在自己浏览器登录后导出这三件套存到本机，工具直接调订单接口：

```
GET https://api-cn-ali.decathlon.com.cn/facade_order/api/v4/orders?page=0&page_size=12&status=&source=
Authorization: Bearer <token>
```

`source` 映射：空=全部、`MPMSTORE`=小程序、`PHYSICAL`=门店、`DIGITAL`=官网及其他。门店线下消费记录就在这个接口里。

商品搜索免登录：先调匿名 token 接口
`POST /facade_identification/connection/api/v1/dcn_cn/anonymous_token`
（body `{client_name:"DCN", social_id:<随机uuid>}`，带 `x-api-key`），
再调搜索接口：

```
POST https://mpm-store.decathlon.com.cn/wcc_bff/api/v1/search_engine/text
Authorization: Bearer <匿名token>
{"filters":[],"pageNum":1,"pageSize":20,"sort":"default","text":"袖套"}
```

返回 `data.total` 与 `data.list`，每项含 `dsmTitle`、`brandDisplayName`、
`price.activePrice/listPrice`、`dsmCode`、`modelCode`。详情页链接为
`https://www.decathlon.com.cn/product-detail?dsm_code=<dsmCode>&model_code=<modelCode>`。
搜索结果不含尺码级库存。

token 过期时工具自动调一次续期接口
`PUT /facade_identification/connection/api/v1/dcn_cn/refresh_token`
（body `{user_token, refresh_code}`，带前端公开配置 `x-api-key`，运行时从官网 JS 动态读取、不硬编码），成功则回写凭证文件并重试。

## 安装

需要 Python 3.10+。

```bash
git clone <本仓库地址>
cd decathlon-mcp-cn
python3 -m venv .venv
.venv/bin/pip install .
```

入口命令：`decathlon-mcp-cn`（stdio MCP server）、`decathlon-import-auth`（导入凭证）。

## 导入登录态（本人操作一次）

工具不实现发验证码登录：官网每步登录都要过滑块验证，须本人处理。

1. 在自己电脑的 Chrome 打开 https://www.decathlon.com.cn ，点“我的”，用手机号验证码登录（可能要过滑块）。
2. 登录后停留在官网页面，按 F12 打开控制台，运行：

   ```js
   copy(JSON.stringify({token:localStorage.token,refresh_code:localStorage.refresh_code,token_time:localStorage.token_time}))
   ```

   剪贴板里就是要导入的 JSON。
3. 把剪贴板内容存成文件后导入：

   ```bash
   python3 scripts/import_auth.py < 导出的文件.json
   # 或安装后：decathlon-import-auth < 导出的文件.json
   ```

   写入 `~/.decathlon-cn/auth.json`（权限 0600），不回显 token 值。
   可用环境变量 `DECATHLON_AUTH_FILE` 覆盖凭证文件路径。

**凭证等同登录态，不要分享、不要提交到任何仓库。** 本仓库 `.gitignore` 已排除 `auth.json` 和 `*.env`。

## MCP 客户端配置

通用 stdio JSON（Claude Code 的 `.mcp.json`、Cursor、其他 MCP 客户端同理）：

```json
{
  "mcpServers": {
    "decathlon": {
      "command": "/path/to/decathlon-mcp-cn/.venv/bin/decathlon-mcp-cn"
    }
  }
}
```

Claude Code 也可以用命令添加：

```bash
claude mcp add decathlon -- /path/to/decathlon-mcp-cn/.venv/bin/decathlon-mcp-cn
```

如需自定义凭证路径，加环境变量：

```json
{
  "mcpServers": {
    "decathlon": {
      "command": "/path/to/decathlon-mcp-cn/.venv/bin/decathlon-mcp-cn",
      "env": { "DECATHLON_AUTH_FILE": "/path/to/auth.json" }
    }
  }
}
```

## 只读边界

- 只读查询：订单列表 GET、商品搜索 POST（查询类）、匿名 token 与 refresh_token 续期。
- 不碰取消订单、支付、售后、发票等写接口。
- 不实现发验证码/滑块登录。
- 凭证只存本机文件（0600），不写进代码或仓库。

## 已知未知数

- `refresh_code` 关掉浏览器后能存活多久，未实测。续期失败时需重新登录导出导入。
- 2026-12-21 实测：商品详情 `GET mpm-store.../wcc_bff/api/v1/product/data?dsm_code=`、线上库存 `facade_order/api/v4/stock/online_stocks`、门店库存 `POST facade_order/api/v2/store_stocks`（body `deal_outline`+`shipping_outline`）均免登录可用（匿名 token）。
- 会员信息 `facade_identification/connection/encr/api/v1/person_info` 返回 AES-CBC 加密 data，密钥与 IV 为官网前端公开配置，运行时动态读取解密（需 `cryptography` 包）；活力值 `facade_benefits/api/v2/energy_point/accounts`。
- 优惠券 `wcc_bff/api/v1/easy/promotion/coupons`、礼品卡 `workshop/gift-card/gift_cards`、收藏夹 `wcc_bff/api/v1/wish/list/items`（page_limit 上限 10）实测可用。
- 订单详情 `wcc_bff/api/v1/wechat/order/v4/details/` 对门店订单返回 500（无详情接口）；官网/小程序订单因账号无此类订单未实测成功路径。
- 2026-12-21 实测续期接口：返回 `{"code":"I05-1001","data":{"user_token":...,"refresh_code":...}}`，每次续期 refresh_code 都会轮换，旧的立即失效；工具已按此结构解析并回写。
- 2026-12-21 已用真实账号验证：订单列表、门店名、商品名、金额与小程序购买记录逐笔一致。接口返回结构为 `data.orders`。
- token 与浏览器会话是否互踢，未实测。
- 商品搜索为模糊匹配且不含尺码级库存；2026-12-21 实测搜 `MORA` 只返回 Mono 太阳镜等近似结果，官网无 MORA 保暖骑行袖套在售。

## 免责声明

非官方项目，与迪卡侬（Decathlon）无关。仅用于查询**自己账号**的购买记录。接口为公开前端资源逆向所得，官方改版后可能失效。使用风险自负，请遵守迪卡侬服务条款与当地法律法规。

## License

MIT，见 [LICENSE](LICENSE)。
