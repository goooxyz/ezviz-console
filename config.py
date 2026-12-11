"""环境变量配置。

所有密钥只从环境变量读，绝不写进代码。
支持同目录下的 .env 文件（直接运行时方便，Docker 部署用 env_file）。
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv():
    """极简 .env 解析：只支持 KEY=VALUE 行，不覆盖已有的环境变量。"""
    path = os.path.join(BASE_DIR, ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception:
        pass


_load_dotenv()


def _get(name, default=""):
    return os.environ.get(name, default).strip()


# ---- 萤石 ----
# EZVIZ_AUTH：AppKey&Secret（分号也兼容，见 ezviz.py）
EZVIZ_AUTH = _get("EZVIZ_AUTH")
EZVIZ_DEVICE_SERIAL = _get("EZVIZ_DEVICE_SERIAL")
EZVIZ_CHANNEL_NO = _get("EZVIZ_CHANNEL_NO", "1") or "1"
# 云台转动速度，0 慢 / 1 中 / 2 快（见 README“未核实”说明）
EZVIZ_PTZ_SPEED = int(_get("EZVIZ_PTZ_SPEED", "1") or "1")
# 直播地址有效期（秒），默认 24 小时
LIVE_EXPIRE_SECONDS = int(_get("LIVE_EXPIRE_SECONDS", "86400") or "86400")

# ---- 腾讯云 COS ----
COS_BUCKET = _get("COS_BUCKET")
COS_REGION = _get("COS_REGION")
COS_SECRET_ID = _get("COS_SECRET_ID")
COS_SECRET_KEY = _get("COS_SECRET_KEY")
# 图库里链接的有效期（秒），默认 1 小时
COS_URL_EXPIRE = int(_get("COS_URL_EXPIRE", "3600") or "3600")

# ---- 控制台本身 ----
HOST = _get("HOST", "0.0.0.0")
PORT = int(_get("PORT", "5000") or "5000")
# 可选的页面登录账号密码：两个都填才开启，不填则不设密码
CONSOLE_USER = _get("CONSOLE_USER")
CONSOLE_PASS = _get("CONSOLE_PASS")
# 录像临时存放目录（录完会传 COS 并删除本地文件）
RECORD_DIR = _get("RECORD_DIR", os.path.join(BASE_DIR, "recordings"))


def ezviz_configured():
    return bool(EZVIZ_AUTH)


def cos_configured():
    return bool(COS_BUCKET and COS_REGION and COS_SECRET_ID and COS_SECRET_KEY)


def auth_enabled():
    return bool(CONSOLE_USER and CONSOLE_PASS)
