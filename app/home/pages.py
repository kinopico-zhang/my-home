"""共享账号层的 HTML 页面: 登录 (全站一张, Tesla scope 内复用)
+ 注册 + 账号管理 + 平台域名验证文件 (静态文件在 app/home/static)。

门厅主页已撤 (拆仓批次): 根路径 / 无条件 302 进 My Music —— 想去别的
应用用各应用的地址或收藏夹, 账号管理还在 /accounts。"""
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from .. import account_store, database
from . import STATIC_DIR, setup_gate

router = APIRouter()

# 平台域名验证文件 (微信等): 名字带 hash 的 TXT 丢进 verify/ 目录,
# 根路径原样吐回。验证方不带 cookie 来抓, 中间件对非保护路径本来就放行
# (未登录不 302); 文件名只认字母数字连字符, 顺带堵目录穿越。
_VERIFY_DIR = Path(__file__).resolve().parent / "verify"
_VERIFY_NAME = re.compile(r"[0-9A-Za-z-]{1,64}")


def _page(fname: str) -> FileResponse:
    """HTML 页面: 允许缓存但必须带 ETag 重新校验 (no-cache), 更新即时生效。"""
    resp = FileResponse(STATIC_DIR / fname)
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@router.get("/", response_class=HTMLResponse)
def home_page() -> RedirectResponse:
    """根路径: 门厅已撤, 无条件 302 进 My Music (未登录在应用 scope 里
    会被再跳一次登录页, 已登录直接进)。"""
    return RedirectResponse("/music", status_code=302)


@router.get("/login", response_class=HTMLResponse)
def login_page() -> FileResponse:
    """登录页 (My Home 的门, 全站唯一)。"""
    return _page("login.html")


@router.get("/tesla/login", response_class=HTMLResponse)
def tesla_login_page() -> FileResponse:
    """Tesla 应用 scope 内的登录页 (门厅那张): 会话过期 302 过来不越界。"""
    return _page("login.html")


@router.get("/register", response_class=HTMLResponse)
def register_page() -> FileResponse:
    """注册页 (凭邀请令牌进入, 无需登录)。"""
    return _page("register.html")

@router.get("/setup", response_model=None)
def setup_page(request: Request,
               users: Session = Depends(database.get_users_db)
               ) -> FileResponse | RedirectResponse:
    """首启引导页: 三步 (管理员 → 数据源 → 地图) 没走完之前是唯一入口,
    不允许跳过。全配齐的部署回登录页; 管理员已在 (中途退出的续走) 而
    未登录的访客, 先去登录页拿会话再回来 —— 后两步的保存接口要会话。"""
    if account_store.admin_exists(users):
        if not setup_gate.wizard_missing():
            return RedirectResponse("/login", status_code=302)
        if account_store.user_for_cookie(
                request.cookies.get("auth", ""), users) is None:
            return RedirectResponse("/login?next=/setup", status_code=302)
    return _page("setup.html")


@router.get("/accounts")
def accounts_page() -> FileResponse:
    """账号管理页 (My Home 共享层, 仅管理员; 非管理员进来只见提示)。"""
    return _page("accounts.html")


@router.get("/test", response_class=HTMLResponse)
def blur_test_page() -> FileResponse:
    """iOS 27 顶栏模糊从零实验页 (2026-10-19): 零逻辑纯静态, 唯一目标 =
    独立模式顶部无高斯模糊。v1 = 与三应用同款 black-translucent 全出血 +
    四味配方叠满 → 模糊仍在; v2 起单变量翻 meta (status-bar-style=black,
    系统画不透明栏, 页面不再伸进顶栏) — 换 meta 须删图标重加, 其余迭代
    只动页内 CSS/DOM (no-cache 现读盘)。v3 实测隐形成立但 80px 白让;
    v4 = 自带 manifest (blur-test-manifest.json) display:fullscreen 让
    状态栏整个不显示 — manifest 同样烙在加图标时, 须重装。不在保护面:
    免登录直访。"""
    return _page("blur-test.html")


@router.api_route("/{name}.txt", methods=["GET", "HEAD"])
def platform_verify_file(name: str) -> FileResponse:
    """根路径的平台验证 TXT (微信域名验证等): 文件在 verify/ 目录里才吐,
    没有 (或名字不合规) 404 —— 与门厅其余路由一样按需部署。"""
    path = _VERIFY_DIR / f"{name}.txt"
    if not _VERIFY_NAME.fullmatch(name) or not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path)
