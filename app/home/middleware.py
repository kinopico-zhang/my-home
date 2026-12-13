"""共享账号层 HTTP 中间件: 旧地址搬家重定向 + 登录拦截 (页面 302 / API 401)
+ 静态放行与缓存策略。挂在主应用上 (app.middleware)。"""
from typing import Awaitable, Callable
from urllib.parse import quote

from fastapi import Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from .. import authentication

# 无需登录即可访问的路径: 登录/注册页及其接口 (邀请令牌本身就是凭证);
# 登出只清 cookie, 不需要有效会话
_PUBLIC_PATHS = frozenset((
    "/login", "/register",
    # 各应用 scope 内的登录页 (2026-09-14 起 scope 收窄, 登录页跟进去,
    # 会话过期 302 不越出 scope, 全屏 App 不弹回 Safari 露地址栏)
    "/tesla/login", "/music/login", "/bookkeeping/login", "/toeic/login",
    # SW 脚本: 更新检查不带 cookie, 必须 200 (无数据, 放行无妨)
    "/music/sw.js",
    "/api/login", "/api/logout",
    "/api/register", "/api/invite-status",
    # 首启引导: 真开口的判据 (无管理员) 在页面/接口内部自验, 中间件不碰库
    "/setup", "/api/setup-status", "/api/setup-admin",
    "/bookkeeping/api/logout", "/music/api/logout", "/toeic/api/logout",
    # 截图收图 (my-money 1.17.0): 快捷指令没有会话 cookie —— 令牌鉴权在端点
    "/bookkeeping/api/receipt"))
_STATIC_PREFIXES = ("/static/", "/tesla/static/", "/bookkeeping/static/",
                    "/music/static/", "/toeic/static/")
# 分享链接面 (My Music): uuid 即凭证, 页面/数据/流/封面全免登录,
# 24 小时过期由各路由自己验 (中间件只管放行前缀)
_PUBLIC_PREFIXES = ("/music/share/",)

# 账号体系从 /tesla 搬到根路径 (账号属于 My Home, 不属于任何一个应用);
# 旧地址 302/307 兼容 —— 手机上的老书签和已经发出去的邀请链接还能用
_MOVED_PAGES = {
    "/tesla/register": "/register",
    "/tesla/accounts": "/accounts",
}
_MOVED_APIS = {
    "/tesla/api/login": "/api/login",
    "/tesla/api/logout": "/api/logout",
    "/tesla/api/register": "/api/register",
    "/tesla/api/invite-status": "/api/invite-status",
    "/tesla/api/me": "/api/me",
    "/tesla/api/account/name": "/api/account/name",
    "/tesla/api/account/password": "/api/account/password",
}


def _moved_target(path: str) -> str | None:
    """旧地址 → 新地址 (没搬过的返回 None); 查询串由中间件续上。"""
    new = _MOVED_PAGES.get(path) or _MOVED_APIS.get(path)
    if new is None and path.startswith("/tesla/accounts/api/"):
        new = "/accounts/api/" + path[len("/tesla/accounts/api/"):]
    return new


# 应用登录页 → 登录后回哪 (登录页在应用 scope 内, 已登录的访客直接回应用)
_APP_LOGIN_ROOTS = {
    "/tesla/login": "/tesla",     # 3.0 单壳: 应用根就是页面 (旧 /tesla/charging 302 回这)
    "/music/login": "/music",
    "/bookkeeping/login": "/bookkeeping",
    "/toeic/login": "/toeic",
}


def _login_redirect(path: str, query: str) -> str:
    """未登录页面 302 到当前应用 scope 内的登录页, 带上原地址 (登录完回去)。

    scope 收窄后 (2026-09-14, 修锁屏封面跳错应用) 不能再全站跳根路径 /login ——
    那会越出应用 scope。门厅层 (/, /accounts) 没有 scope 问题, 仍是 /login。"""
    target = "/login"
    for prefix, login_path in (("/tesla", "/tesla/login"),
                               ("/music", "/music/login"),
                               ("/bookkeeping", "/bookkeeping/login"),
                               ("/toeic", "/toeic/login")):
        if path == prefix or path.startswith(prefix + "/"):
            target = login_path
            break
    if path != target:
        origin = path + (("?" + query) if query else "")
        target += "?next=" + quote(origin, safe="")
    return target


def _is_protected(path: str) -> bool:
    """保护面: 四个应用 + 账号管理页 + 账号接口 (me / 自助改)。

    根路径 / 不在其中 —— 门厅已撤, 它是无条件 302 进 /music (见 pages.py),
    未登录会在应用 scope 里被再拦一次。"""
    if path.startswith(("/tesla", "/bookkeeping", "/music", "/toeic",
                         "/accounts")):
        return True
    return path == "/api/me" or path.startswith("/api/account/")


async def auth_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """旧地址搬家重定向; 页面未登录跳登录页, API 未登录 401; 静态放行 + 缓存策略。

    My Home (根路径) 是共享层: 账号体系 + 四个应用, 同一枚会话 cookie (path=/)。"""
    path = request.url.path
    moved = _moved_target(path)
    if moved is not None:
        if request.url.query:
            moved += "?" + request.url.query
        # 接口用 307 保住方法与请求体, 页面 302 即可
        api_move = moved.startswith(("/api/", "/accounts/api/"))
        return RedirectResponse(moved, status_code=307 if api_move else 302)
    token_ok = authentication.check_token(request.cookies.get("auth", ""))
    protected = _is_protected(path)
    is_api = protected and "/api/" in path
    resp: Response
    if path == "/login" and token_ok:
        # 已登录的访客不再看表单, 直接进默认应用 (门厅已撤)
        resp = RedirectResponse("/music", status_code=302)
    elif path in _APP_LOGIN_ROOTS and token_ok:
        # 应用自己的登录页: 已登录直接回该应用
        resp = RedirectResponse(_APP_LOGIN_ROOTS[path], status_code=302)
    elif (path in _PUBLIC_PATHS or path.startswith(_STATIC_PREFIXES)
          # 截图记账表单通行证跳板 (my-money 1.18.6): 带签名票据自验自发会话
          or path.startswith("/bookkeeping/form/")
          or path.startswith(_PUBLIC_PREFIXES)):
        resp = await call_next(request)
    elif is_api and not token_ok:
        resp = JSONResponse({"detail": "未登录"}, status_code=401)
    elif protected and not is_api and not token_ok:
        resp = RedirectResponse(_login_redirect(path, request.url.query),
                                status_code=302)
    else:
        resp = await call_next(request)
    if is_api:
        # API 数据 (如 map config) 禁止缓存, 否则配置更新后浏览器仍用旧响应;
        # 接口自带 Cache-Control 的 (2026-09-25 起轨迹类接口带 ETag 走 304
        # 重校验) 尊重接口自己发的 —— no-store 一盖 304 就永远命中不了
        if "cache-control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-store"
    elif path.startswith(_STATIC_PREFIXES):
        # JS 工具 (trackutil 等) 迭代频繁, 必须重新校验; ETag 命中时 304 很便宜。
        # 只发 Last-Modified 时浏览器走启发式缓存, 会继续用旧 JS (动画因此冻住过)。
        # 带版本参数 (?v=N) 的资源是例外: 版本号一改 URL 就换, 同一 URL 的内容
        # 永不回头 (三个应用的门禁测试都钉着 HTML 里的版本串) → immutable 长缓存,
        # 重开页面不再整排 304 校验 (2026-09-25 用户点名充分利用浏览器缓存)。
        if "v" in request.query_params:
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            resp.headers["Cache-Control"] = "no-cache"
    return resp
