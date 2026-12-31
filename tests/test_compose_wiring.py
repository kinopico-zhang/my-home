"""组合装配测试: 合成包装载, 环境默认值归一, 四应用挂载 + 全站同鉴权。
四个子仓各自的业务测试在 apps/*/tests 里, 这里只管"拼起来"这一层。
My Monitor 已下线存档 (2026-10-29): 不装载、不挂载 (子仓代码留档)。"""
import os
import sys
from pathlib import Path

import app.main as m


def test_synthetic_packages_loaded():
    """四个子仓以合成顶级前缀装载: 各自的 app 包独立存在, 与本仓 app 不串名
    (五仓的包名都叫 app, 靠前缀区分)。"""
    import app  # pylint: disable=import-outside-toplevel
    for prefix, repo in (("mymusic", "my-music"), ("mymoney", "my-money"),
                         ("mytesla", "my-tesla"), ("mytoeic", "my-toeic")):
        mod = sys.modules[f"{prefix}.app"]
        assert mod.__file__ is not None, prefix   # mypy 收窄: 合成包有真实文件
        pkg_dir = Path(mod.__file__).resolve().parent
        assert pkg_dir.name == "app"
        assert pkg_dir.parent.name == repo, prefix   # 真是 apps/<repo>/app
        assert mod is not app, prefix
    # 装配用的模块句柄与 sys.modules 里的是同一份 (无重复加载)
    assert m.music_webapp is sys.modules["mymusic.app.music.webapp"]
    assert m.bookkeeping_webapp is sys.modules["mymoney.app.bookkeeping.webapp"]
    assert m.tesla_charging is sys.modules["mytesla.app.tesla.routers.charging"]
    assert m.toeic_webapp is sys.modules["mytoeic.app.toeic.webapp"]
    # 存档子仓不再装载: mymonitor 前缀不存在
    assert "mymonitor.app" not in sys.modules


def test_env_defaults_point_at_home_data(monkeypatch):
    """子仓库文件的默认值指到本仓 data/ —— 拆仓后五份库 + 会话密钥仍归
    一处 (单点登录, 生产数据不散落到子仓目录); env 已设的用户值优先。"""
    data = m.ROOT / "data"
    expected = {
        "MYHOME_USERS_DB": str(data / "users.db"),
        "MYHOME_SECRET_FILE": str(m.ROOT / ".session_secret"),
        "MYTESLA_MUSIC_DB": f"sqlite:///{data / 'music.db'}",
        "MYTESLA_BOOKKEEPING_DB": f"sqlite:///{data / 'bookkeeping.db'}",
        "MYTESLA_DB": f"sqlite:///{data / 'mytesla.db'}",
        "MYTOEIC_DB": f"sqlite:///{data / 'mytoeic.db'}",
        "MAP_CACHE_FILE": str(data / "tracks_cache.json"),
    }
    for key in expected:
        monkeypatch.delenv(key, raising=False)
    m._env_defaults()
    for key, value in expected.items():
        assert os.environ[key] == value, key
    # setdefault 语义: env 里已有的 (用户自定路径) 不被覆盖
    monkeypatch.setenv("MYTESLA_DB", "sqlite:///custom.db")
    m._env_defaults()
    assert os.environ["MYTESLA_DB"] == "sqlite:///custom.db"


def test_four_apps_mounted_and_gated(client, auth):
    """四应用都挂在组合应用下: 未登录按各自 scope 拦截, 登录后同一枚
    cookie (根 /api/login 签发) 四个应用全通行 —— 账号体系是共享的。"""
    # auth 夹具登的是 client 这同一个实例 (夹具按名共享), 匿名视角要新建
    from fastapi.testclient import TestClient  # pylint: disable=import-outside-toplevel
    anon = TestClient(m.app)
    for path in ("/tesla", "/bookkeeping", "/music", "/toeic"):
        r = anon.get(path, follow_redirects=False)
        assert r.status_code == 302, path
        assert "/login?next=" in r.headers["location"], path
    for path, marker in (("/tesla", "My Tesla"),
                         ("/bookkeeping", "My Money"),
                         ("/music", "My Music"),
                         ("/toeic", "My TOEIC")):
        r = auth.get(path)
        assert r.status_code == 200, path
        assert marker in r.text, path
    # 挂载点裸地址不再 307 跳斜杠版 (2026-10-03 灭冷启动白付一跳): 子仓
    # webapp 的 bare_root 路由由本仓 include, 直出页面 — 这里钉装配线真接上了
    r = auth.get("/bookkeeping", follow_redirects=False)
    assert r.status_code == 200 and "My Money" in r.text
    # 主页 HTML 带 ?v= 的走一年 immutable (1.7.3 秒开批): 子仓 _page 认
    # 版本号, 本仓中间件对页面响应不设缓存头 —— 组合层不得把它盖掉
    v = auth.get("/bookkeeping/?v=1")
    assert v.status_code == 200
    assert v.headers["cache-control"] == "public, max-age=31536000, immutable"
    # 子页 1.8.0 起住进主页的推入层: 老地址 307 落回主页 (不 404 — 404 也会
    # 被长缓存钉一年), 子页的样式/脚本全随主页 immutable 一起装
    r = auth.get("/bookkeeping/settings", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/bookkeeping/"
    # 静态各归各: 共享层小件挂根 /static, 三应用自己的静态在各自 scope
    for asset in ("/static/menu-user.js", "/tesla/static/js/gcj02.js",
                  "/bookkeeping/static/bookkeeping-state.js",
                  "/music/static/js/music-settings-view.js",
                  "/toeic/static/toeic-cards.js"):
        assert auth.get(asset).status_code == 200, asset


def test_app_engines_wired(auth):
    """子应用的接口真的打到 conftest 注入的临时库 —— 引擎接线到位,
    不只是页面挂上了 (库由 isolate 换成 SQLite, 免真实数据)。
    2026-12-29 教训补钉: 子仓新路由要在本仓 app/main.py 装配线一起挂
    (子仓自己的 main.py 只有独立部署才走) —— 3.16.0 年度回顾首发
    404 即漏了这条线, 这里把新路由也钉进引擎对账, 漏挂直接红。"""
    assert auth.get("/music/api/albums").status_code == 200
    assert auth.get("/tesla/map/api/summary").status_code == 200
    assert auth.get("/tesla/yearreview/api/review").status_code == 200
    assert auth.get("/bookkeeping/changelog/api/entries").status_code == 200
    assert auth.get("/toeic/api/summary").status_code == 200


def test_monitor_app_retired(client):
    """My Monitor 下线: /monitor 页面与 API 全部摘除 (404), 不再装载子仓。"""
    for path in ("/monitor", "/monitor/api/status",
                 "/monitor/static/js/monitor.js"):
        assert client.get(path, follow_redirects=False).status_code == 404, path


def test_submodules_registered():
    """四个 submodule 都登记在 .gitmodules。my-monitor 已下线 (2026-10-29)
    且 GitHub 远程仓已不存在 —— 2026-12-31 实锤递归 checkout 404 连挂
    CI 三轮, submodule 退役: 代码留本地盘 (.gitignore 收编不跟踪)。"""
    gitmodules = (m.ROOT / ".gitmodules").read_text(encoding="utf-8")
    for name, url in (("my-music", "git@github.com:kinopico-zhang/my-music.git"),
                      ("my-money", "git@github.com:kinopico-zhang/my-money.git"),
                      ("my-tesla", "git@github.com:kinopico-zhang/my-tesla.git"),
                      ("my-toeic", "git@github.com:kinopico-zhang/my-toeic.git")):
        assert f"apps/{name}" in gitmodules, name
        assert url in gitmodules, name
