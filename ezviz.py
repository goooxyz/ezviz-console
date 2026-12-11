"""萤石开放平台客户端（只用 Python 标准库）。

接口约定参考已实测通过的 ezviz_capture.py：
  POST https://open.ys7.com/api/lapp/token/get       换 AccessToken
  POST https://open.ys7.com/api/lapp/device/list     查设备列表
  POST https://open.ys7.com/api/lapp/device/capture  抓拍
另外用到（已从萤石开放平台公开资料核对地址，方向值见 README 说明）：
  POST https://open.ys7.com/api/lapp/live/address/limited  取指定有效期直播地址
  POST https://open.ys7.com/api/lapp/live/video/open       开通直播
  POST https://open.ys7.com/api/lapp/live/video/list       查已有直播地址
  POST https://open.ys7.com/api/lapp/device/ptz/start      云台开始转动
  POST https://open.ys7.com/api/lapp/device/ptz/stop       云台停止转动
  POST https://open.ys7.com/api/lapp/device/preset/add     新增预置点
  POST https://open.ys7.com/api/lapp/device/preset/move    转到预置点
  POST https://open.ys7.com/api/lapp/device/preset/clear   删除预置点

Token 只保存在内存里，绝不写日志、不写文件。
"""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config

BASE = "https://open.ys7.com"

# 云台方向：名字 -> 接口 direction 值
# 0 上 1 下 2 左 3 右 4 左上 5 左下 6 右上 7 右下 8 放大 9 缩小
DIRECTIONS = {
    "up": 0,
    "down": 1,
    "left": 2,
    "right": 3,
    "up-left": 4,
    "down-left": 5,
    "up-right": 6,
    "down-right": 7,
    "zoom-in": 8,
    "zoom-out": 9,
}


class EzvizError(Exception):
    """面向用户的错误，文案可直接显示在页面上。"""


def _http_post(url, data, timeout=30):
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return {"code": str(e.code), "msg": "请求失败 HTTP " + str(e.code)}
    except Exception as e:
        return {"code": "net_error", "msg": str(e)}


def _check(resp, what):
    """code 不是 200 就抛错；返回 data。"""
    if str(resp.get("code")) != "200":
        raise EzvizError("%s失败：%s" % (what, resp.get("msg") or resp.get("code")))
    return resp.get("data") or {}


def _ms_to_sec(value):
    """毫秒时间戳转秒，解析失败返回 0。"""
    try:
        return int(value) / 1000.0
    except (TypeError, ValueError):
        return 0


def parse_auth(raw):
    """EZVIZ_AUTH 解析成 (appKey, appSecret)，支持 & 分隔，分号兼容。"""
    raw = (raw or "").strip()
    if not raw:
        return None, None
    if "&" in raw:
        key, secret = raw.split("&", 1)
    elif ";" in raw:
        key, secret = raw.split(";", 1)
    else:
        return None, None
    return key.strip(), secret.strip()


class EzvizClient:
    def __init__(self):
        self._token = None
        self._token_expire_at = 0  # 秒时间戳
        self._api_base = BASE
        self._serial = None
        self._live = None           # 缓存的直播地址
        self._live_expires_at = 0   # 缓存过期时间（秒时间戳）
        self._ptz_lock = threading.Lock()
        self._ptz_token = 0         # 云台动作计数：开始/停止都会加 1

    # ---- 基础 ----
    def _get_token(self):
        """取 AccessToken，内存缓存，快过期才重新换。"""
        if self._token and time.time() < self._token_expire_at - 3600:
            return self._token
        app_key, app_secret = parse_auth(config.EZVIZ_AUTH)
        if not app_key or not app_secret:
            raise EzvizError("没配萤石账号：请设置环境变量 EZVIZ_AUTH，格式是 AppKey&Secret")
        resp = _http_post(
            BASE + "/api/lapp/token/get",
            {"appKey": app_key, "appSecret": app_secret},
        )
        data = _check(resp, "换 Token")
        token = data.get("accessToken")
        if not token:
            raise EzvizError("换 Token 失败：没拿到 Token")
        # expireTime 是毫秒时间戳；没有就默认 7 天
        expire_ms = data.get("expireTime") or 0
        try:
            expire_at = int(expire_ms) / 1000.0
        except (TypeError, ValueError):
            expire_at = 0
        if expire_at <= time.time():
            expire_at = time.time() + 7 * 24 * 3600
        self._token = token
        self._token_expire_at = expire_at
        self._api_base = data.get("areaDomain") or BASE
        return token

    def _post(self, path, extra=None):
        token = self._get_token()
        data = {"accessToken": token}
        if extra:
            data.update(extra)
        return _http_post(self._api_base + path, data)

    def resolve_serial(self):
        """要用的摄像头序列号：环境变量优先，否则取账号下第一台在线的。"""
        if config.EZVIZ_DEVICE_SERIAL:
            return config.EZVIZ_DEVICE_SERIAL
        if self._serial:
            return self._serial
        data = _check(self._post("/api/lapp/device/list", {"pageStart": 0, "pageSize": 10}), "查设备列表")
        devices = data if isinstance(data, list) else []
        for dev in devices:
            if str(dev.get("status")) == "1":
                self._serial = dev.get("deviceSerial")
                return self._serial
        raise EzvizError("账号下没有在线的摄像头")

    # ---- 状态 ----
    def device_status(self):
        """返回 {serial, name, model, online}，供状态接口用。"""
        serial = self.resolve_serial()
        data = _check(self._post("/api/lapp/device/list", {"pageStart": 0, "pageSize": 10}), "查设备列表")
        devices = data if isinstance(data, list) else []
        for dev in devices:
            if dev.get("deviceSerial") == serial:
                return {
                    "serial": serial,
                    "name": dev.get("deviceName") or "",
                    "model": dev.get("deviceType") or "",
                    "online": str(dev.get("status")) == "1",
                }
        return {"serial": serial, "name": "", "model": "", "online": False}

    # ---- 直播 ----
    def live_address(self):
        """取直播地址。优先取指定有效期的地址；没开通就先开通再取。

        地址会缓存在内存里反复用，不会每次打开页面都新开一路流——
        萤石对同一台摄像头同时看的人数有限制，开太多路就会报“观看人数过多”。
        """
        if self._live and time.time() < self._live_expires_at - 600:
            return self._live
        serial = self.resolve_serial()
        channel = config.EZVIZ_CHANNEL_NO
        resp = self._post(
            "/api/lapp/live/address/limited",
            {"deviceSerial": serial, "channelNo": channel,
             "expireTime": config.LIVE_EXPIRE_SECONDS},
        )
        fields = None
        end_at = 0
        if str(resp.get("code")) == "200" and resp.get("data"):
            fields = self._live_fields(resp["data"])
            end_at = _ms_to_sec(resp["data"].get("endTime"))
        if fields is None or (not fields.get("hls") and not fields.get("hlsHd")):
            # 可能还没开通直播：开通一次再取
            self._post("/api/lapp/live/video/open", {"source": "%s:%s" % (serial, channel)})
            resp = self._post(
                "/api/lapp/live/address/limited",
                {"deviceSerial": serial, "channelNo": channel,
                 "expireTime": config.LIVE_EXPIRE_SECONDS},
            )
            if str(resp.get("code")) == "200" and resp.get("data"):
                fields = self._live_fields(resp["data"])
                end_at = _ms_to_sec(resp["data"].get("endTime"))
        if fields is None or (not fields.get("hls") and not fields.get("hlsHd")):
            # 最后兜底：查已有直播列表
            data = _check(self._post("/api/lapp/live/video/list", {"pageStart": 0, "pageSize": 10}), "取直播地址")
            items = data if isinstance(data, list) else []
            for item in items:
                if item.get("deviceSerial") == serial and str(item.get("channelNo")) == str(channel):
                    fields = self._live_fields(item)
                    end_at = _ms_to_sec(item.get("endTime"))
                    break
        if fields is None or (not fields.get("hls") and not fields.get("hlsHd")):
            raise EzvizError("取直播地址失败：" + str(resp.get("msg") or "直播未开通"))
        if not end_at or end_at <= time.time():
            end_at = time.time() + config.LIVE_EXPIRE_SECONDS
        self._live = fields
        self._live_expires_at = end_at
        return fields

    @staticmethod
    def _live_fields(data):
        # address/limited 返回的字段名和 address/get 不一样：
        # 标清 HLS 叫 liveAddress，高清 HLS 叫 hdAddress，这里都认。
        return {
            "hls": data.get("hls") or data.get("liveAddress") or "",
            "hlsHd": data.get("hlsHd") or data.get("hdAddress") or "",
            "rtmp": data.get("rtmp") or "",
            "rtmpHd": data.get("rtmpHd") or "",
            "flv": data.get("flvAddress") or "",
            "flvHd": data.get("hdFlvAddress") or "",
            "status": data.get("status"),
        }

    # ---- 抓拍 ----
    def capture(self):
        """抓拍一张，返回萤石给的照片链接。"""
        serial = self.resolve_serial()
        data = _check(
            self._post("/api/lapp/device/capture",
                       {"deviceSerial": serial, "channelNo": config.EZVIZ_CHANNEL_NO}),
            "抓拍",
        )
        pic_url = data.get("picUrl")
        if not pic_url:
            raise EzvizError("抓拍失败：没拿到照片链接")
        return pic_url

    # ---- 云台 ----
    def ptz_start(self, direction_name):
        direction = DIRECTIONS.get(direction_name)
        if direction is None:
            raise EzvizError("方向不对：" + str(direction_name))
        serial = self.resolve_serial()
        _check(
            self._post("/api/lapp/device/ptz/start",
                       {"deviceSerial": serial, "channelNo": config.EZVIZ_CHANNEL_NO,
                        "direction": direction, "speed": config.EZVIZ_PTZ_SPEED}),
            "云台转动",
        )
        # 保险：如果 10 秒后还没收到停止（比如页面关了），自动停住，别一直转下去
        with self._ptz_lock:
            self._ptz_token += 1
            token = self._ptz_token
        threading.Thread(target=self._ptz_auto_stop, args=(token,), daemon=True).start()

    def _ptz_auto_stop(self, token):
        time.sleep(10)
        with self._ptz_lock:
            if token != self._ptz_token:
                return
            self._ptz_token += 1
        try:
            self._ptz_stop_request(0)
        except Exception:
            pass

    def ptz_stop(self, direction_name=None):
        with self._ptz_lock:
            self._ptz_token += 1
        direction = DIRECTIONS.get(direction_name) if direction_name else 0
        self._ptz_stop_request(direction)

    def _ptz_stop_request(self, direction):
        serial = self.resolve_serial()
        _check(
            self._post("/api/lapp/device/ptz/stop",
                       {"deviceSerial": serial, "channelNo": config.EZVIZ_CHANNEL_NO,
                        "direction": direction}),
            "云台停止",
        )

    # ---- 预置点 ----
    def preset_add(self):
        """保存当前位置为预置点，返回新预置点的编号。"""
        serial = self.resolve_serial()
        data = _check(
            self._post("/api/lapp/device/preset/add",
                       {"deviceSerial": serial, "channelNo": config.EZVIZ_CHANNEL_NO}),
            "保存预置点",
        )
        return data.get("index")

    def preset_move(self, index):
        serial = self.resolve_serial()
        _check(
            self._post("/api/lapp/device/preset/move",
                       {"deviceSerial": serial, "channelNo": config.EZVIZ_CHANNEL_NO,
                        "index": int(index)}),
            "转到预置点",
        )

    def preset_clear(self, index):
        serial = self.resolve_serial()
        _check(
            self._post("/api/lapp/device/preset/clear",
                       {"deviceSerial": serial, "channelNo": config.EZVIZ_CHANNEL_NO,
                        "index": int(index)}),
            "删除预置点",
        )


# 全局单例（Token 缓存在这里）
client = EzvizClient()
