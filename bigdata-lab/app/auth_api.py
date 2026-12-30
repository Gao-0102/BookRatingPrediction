"""P4-6 用户注册 / 登录 / 会话认证接口（身份隔离入口）。

安全设计：
- 口令：PBKDF2-HMAC-SHA256（stdlib hashlib，不引入新依赖），每用户独立
  16 字节盐，210,000 次迭代；存储复合串 "pbkdf2_sha256$iter$salt_hex$hash_hex"，
  绝不存明文。登录校验使用 hmac.compare_digest 常量时间比较。
- 会话：服务端会话表 t_platform_session。Cookie 令牌 = secrets.token_urlsafe(32)
  （256 bit 熵），DB 只存令牌的 SHA-256 哈希（session_id）；Cookie 属性
  HttpOnly + SameSite=Lax（本项目为同源部署，Lax 即可防御跨站读）。
  过期时间由环境变量 SESSION_TTL_HOURS 配置（默认 24h），令牌明文只在
  Set-Cookie 响应头出现一次，之后无法从 DB 还原。
- 密钥/凭据纪律：本机制不依赖对称签名密钥（随机会话令牌自证），
  不硬编码任何秘密；数据库凭据走既有 .env/compose 注入。

身份隔离（本阶段重点）：
- platform_user_id 只能来自认证会话（Cookie），前端不能通过请求参数指定
  或伪造；行为接口对 platform_user_id 一律以会话身份为准。
- bx_user_id 属于 BX 历史数据集 ID 空间，仅限可信内部流程使用：
  请求必须携带 X-Internal-Token 且与环境变量 INTERNAL_API_TOKEN 匹配
  （internal 模式）；该令牌通过 bigdata-lab/.env 注入，不进代码/文档。
  未设置 INTERNAL_API_TOKEN 时默认拒绝（fail-closed，P4-7 收紧）；
  仅显式 INTERNAL_API_LEGACY_MODE=1 才进入本地遗留测试模式，启动时在
  日志中告警。
- 平台用户与 BX 历史用户不做任何自动映射；普通平台用户不可能通过本
  API 伪造 BX 用户行为。
"""
import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pymysql
import pymysql.cursors
from fastapi import APIRouter, HTTPException, Request, Response

from .db import connect

router = APIRouter(prefix="/api/auth", tags=["auth"])

SESSION_COOKIE = "bd_session"
PBKDF2_ITERATIONS = 210_000
PBKDF2_ALGO_TAG = "pbkdf2_sha256"
SESSION_TTL_HOURS = int(os.environ.get("SESSION_TTL_HOURS", "24"))
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
PASSWORD_MIN_LEN = 8
PASSWORD_MAX_LEN = 128

INTERNAL_TOKEN_ENV = "INTERNAL_API_TOKEN"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _internal_token() -> str | None:
    return os.environ.get(INTERNAL_TOKEN_ENV) or None


def is_internal_request(request: Request) -> bool:
    """内部可信调用判定：X-Internal-Token 与环境变量匹配。

    P4-7 正式运行模式（默认，安全优先）：
    - INTERNAL_API_TOKEN 已配置：请求必须携带匹配的 X-Internal-Token。
    - INTERNAL_API_TOKEN 未配置：默认拒绝（fail-closed），不再自动免认证
      放行。仅当显式设置 INTERNAL_API_LEGACY_MODE=1（P4-5 本地内部测试
      专用开关）时才退回遗留免认证模式，且该模式绝不能用于正式运行。
    """
    expected = _internal_token()
    if not expected:
        return os.environ.get("INTERNAL_API_LEGACY_MODE", "").strip() == "1"
    supplied = request.headers.get("X-Internal-Token") or ""
    return hmac.compare_digest(supplied, expected)


def require_internal(request: Request):
    if not is_internal_request(request):
        raise HTTPException(403, "内部接口拒绝访问（X-Internal-Token 不匹配）")


# ---------------------------------------------------------------- 口令哈希


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                             PBKDF2_ITERATIONS)
    return f"{PBKDF2_ALGO_TAG}${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != PBKDF2_ALGO_TAG:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- 会话


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(cur, platform_user_id: str) -> str:
    """创建会话；返回明文令牌（仅通过 Set-Cookie 下发一次）。"""
    token = secrets.token_urlsafe(32)
    now = _now()
    cur.execute(
        "INSERT INTO t_platform_session "
        "(session_id, platform_user_id, created_at, expires_at, last_seen_at) "
        "VALUES (%s,%s,%s,%s,%s)",
        (_token_hash(token), platform_user_id, now,
         now + timedelta(hours=SESSION_TTL_HOURS), now))
    return token


def get_session_user(request: Request) -> dict | None:
    """校验 Cookie 会话；有效返回平台用户行，否则 None。

    过期/已吊销会话一律视为无效；登录态验证不做自动续期（到期需重登录）。
    """
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT u.platform_user_id, u.username, u.display_name, u.status, "
            "       u.role "
            "FROM t_platform_session s "
            "JOIN t_platform_user u ON u.platform_user_id=s.platform_user_id "
            "WHERE s.session_id=%s AND s.revoked_at IS NULL "
            "      AND s.expires_at > %s", (_token_hash(token), _now()))
        user = cur.fetchone()
        if user and user["status"] == "active":
            return user
        return None
    except pymysql.err.MySQLError:
        return None
    finally:
        conn.close()


def require_session_user(request: Request) -> dict:
    """需要登录；未登录/会话失效统一 401（不区分原因，避免枚举）。"""
    user = get_session_user(request)
    if not user:
        raise HTTPException(401, "未登录或会话已失效")
    return user


def require_admin(request: Request) -> dict:
    """P4-Admin-1：管理员权限依赖（后端为最终安全边界）。

    实时授权保证（任务书 §4.2）：role 来自 get_session_user 的本次请求
    实时数据库查询（本函数无任何缓存层），管理员被降级后，下一次请求
    即返回 403；登录时曾是管理员不会保留任何特权。
    admin 与 INTERNAL_API_TOKEN（BX 内部身份信任域）完全独立、互不授予。
    """
    user = require_session_user(request)  # 未登录 → 401
    if user.get("role") != "admin":
        raise HTTPException(403, "需要管理员权限")
    return user


# ---------------------------------------------------------------- 路由


@router.post("/register")
def register(body: dict, response: Response):
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    display_name = str(body.get("display_name") or "").strip() or None
    if not USERNAME_RE.match(username):
        raise HTTPException(400, "用户名须为 3–32 位字母/数字/下划线/连字符")
    if not (PASSWORD_MIN_LEN <= len(password) <= PASSWORD_MAX_LEN):
        raise HTTPException(400, f"密码长度须为 {PASSWORD_MIN_LEN}–{PASSWORD_MAX_LEN} 位")

    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        # 用户名唯一性：DB 有 uk_pu_username 兜底，这里先查给出明确错误
        cur.execute("SELECT 1 FROM t_platform_user WHERE username=%s",
                    (username,))
        if cur.fetchone():
            raise HTTPException(409, "用户名已存在")
        platform_user_id = "pu_" + uuid.uuid4().hex[:12]
        now = _now()
        cur.execute(
            "INSERT INTO t_platform_user "
            "(platform_user_id, username, display_name, status, role, "
            " password_hash, password_algo, created_at, updated_at) "
            "VALUES (%s,%s,%s,'active','user',%s,%s,%s,%s)",
            (platform_user_id, username, display_name,
             hash_password(password), PBKDF2_ALGO_TAG, now, now))
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except pymysql.err.MySQLError as e:
        conn.rollback()
        # 并发注册同名：唯一键冲突收敛为 409
        if e.args and e.args[0] == 1062:
            raise HTTPException(409, "用户名已存在") from e
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()

    # 注册即登录（创建会话，免二次输入）
    conn = connect()
    try:
        cur = conn.cursor()
        token = create_session(cur, platform_user_id)
        conn.commit()
    finally:
        conn.close()
    _set_session_cookie(response, token)
    return {"registered": True, "platform_user_id": platform_user_id,
            "username": username}


@router.post("/login")
def login(body: dict, response: Response):
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    if not username or not password:
        raise HTTPException(400, "用户名与密码必填")

    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT platform_user_id, username, password_hash, status "
            "FROM t_platform_user WHERE username=%s", (username,))
        user = cur.fetchone()
        # 用户不存在与密码错误统一提示（防用户名枚举）
        if not user or not verify_password(password, user["password_hash"]):
            raise HTTPException(401, "用户名或密码错误")
        if user["status"] != "active":
            raise HTTPException(403, "账号已被禁用")
        token = create_session(cur, user["platform_user_id"])
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except pymysql.err.MySQLError as e:
        conn.rollback()
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()
    _set_session_cookie(response, token)
    return {"logged_in": True, "platform_user_id": user["platform_user_id"],
            "username": user["username"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        conn = connect()
        try:
            cur = conn.cursor()
            cur.execute(
                "UPDATE t_platform_session SET revoked_at=%s "
                "WHERE session_id=%s AND revoked_at IS NULL",
                (_now(), _token_hash(token)))
            conn.commit()
        except pymysql.err.MySQLError as e:
            conn.rollback()
            raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
        finally:
            conn.close()
    response.delete_cookie(SESSION_COOKIE)
    return {"logged_out": True}


@router.get("/me")
def me(request: Request):
    user = get_session_user(request)
    if not user:
        return {"authenticated": False}
    return {"authenticated": True,
            "platform_user_id": user["platform_user_id"],
            "username": user["username"],
            "display_name": user["display_name"],
            "role": user.get("role", "user")}


def _set_session_cookie(response: Response, token: str):
    # P4-7：secure 属性由环境变量 COOKIE_SECURE 配置（HTTPS 部署置 true），
    # 本地 HTTP 环境保持 false；不以硬编码方式牺牲任一环境的安全性
    secure = os.environ.get("COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes")
    response.set_cookie(
        SESSION_COOKIE, token,
        max_age=SESSION_TTL_HOURS * 3600,
        httponly=True, samesite="lax", secure=secure,
        path="/")
