# decathlon-mcp-cn

迪卡侬中国购买记录只读 MCP server（非官方）。让 AI 助手查你自己迪卡侬会员账号的购买记录，含**门店线下消费**、小程序、官网三个来源。

## 工具

| 工具 | 说明 |
| --- | --- |
| `list_orders` | 查询购买记录。参数：`source`（`all`=全部 / `miniprogram`=小程序 / `store`=门店 / `online`=官网及其他）、`page`（页码从 0 开始，不传则拉全量）、`page_size`（默认 12）、`raw`（是否原样返回接口 JSON） |
| `auth_status` | 查看登录凭证导入状态：是否已导入、是否有 refresh_code、token_time、是否过期。不回显 token 值 |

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

- 只调订单列表 GET 接口；唯一非 GET 请求是 refresh_token 续期。
- 不碰取消订单、支付、售后、发票等写接口。
- 不实现发验证码/滑块登录。
- 凭证只存本机文件（0600），不写进代码或仓库。

## 已知未知数

- `refresh_code` 关掉浏览器后能存活多久，未实测。续期失败时需重新登录导出导入。
- 2026-12-21 实测续期接口：返回 `{"code":"I05-1001","data":{"user_token":...,"refresh_code":...}}`，每次续期 refresh_code 都会轮换，旧的立即失效；工具已按此结构解析并回写。
- 2026-12-21 已用真实账号验证：订单列表、门店名、商品名、金额与小程序购买记录逐笔一致。接口返回结构为 `data.orders`。
- token 与浏览器会话是否互踢，未实测。

## 免责声明

非官方项目，与迪卡侬（Decathlon）无关。仅用于查询**自己账号**的购买记录。接口为公开前端资源逆向所得，官方改版后可能失效。使用风险自负，请遵守迪卡侬服务条款与当地法律法规。

## License

MIT，见 [LICENSE](LICENSE)。
