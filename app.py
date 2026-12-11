"""萤石摄像头控制台：看直播、转云台、抓拍、手动录像，照片和录像存腾讯云 COS。

启动：python app.py（先配好 .env 或环境变量，见 .env.example）
所有接口都返回 JSON：成功 {"ok": true, ...}，失败 {"ok": false, "error": "原因"}，
绝不把异常堆栈和密钥返回给浏览器。
"""
import hmac
import logging
import urllib.request
from datetime import datetime

from flask import Flask, jsonify, render_template, request

import config
import cos_store
from ezviz import EzvizError, client as ezviz
from recorder import RecordError, recorder

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ezviz-console")

app = Flask(__name__)


# ---- 可选的页面登录 ----
def _check_auth():
    if not config.auth_enabled():
        return True
    auth = request.authorization
    if not auth:
        return False
    user_ok = hmac.compare_digest(auth.username or "", config.CONSOLE_USER)
    pass_ok = hmac.compare_digest(auth.password or "", config.CONSOLE_PASS)
    return user_ok and pass_ok


@app.before_request
def _auth_guard():
    if request.path.startswith("/api/") or request.path in ("/", "/index.html"):
        if not _check_auth():
            return jsonify({"ok": False, "error": "需要登录"}), 401, {
                "WWW-Authenticate": 'Basic realm="ezviz-console"'
            }


# ---- 通用错误处理：绝不返回堆栈 ----
@app.errorhandler(404)
@app.errorhandler(405)
def _handle_not_found(e):
    return jsonify({"ok": False, "error": "没有这个接口或页面"}), e.code


@app.errorhandler(Exception)
def _handle_error(e):
    from werkzeug.exceptions import HTTPException

    if isinstance(e, HTTPException):
        return jsonify({"ok": False, "error": "没有这个接口或页面"}), e.code
    log.exception("接口出错：%s %s", request.method, request.path)
    return jsonify({"ok": False, "error": "服务器出错，请稍后再试"}), 500


def _err(e, status=400):
    return jsonify({"ok": False, "error": str(e)}), status


# ---- 页面 ----
@app.route("/")
def index():
    return render_template("index.html")


# ---- 状态 ----
@app.route("/api/status")
def api_status():
    info = {
        "ezviz_configured": config.ezviz_configured(),
        "cos_configured": config.cos_configured(),
        "auth_enabled": config.auth_enabled(),
        "recording": recorder.status()["running"],
        "device": None,
        "device_error": None,
    }
    if config.ezviz_configured():
        try:
            info["device"] = ezviz.device_status()
        except EzvizError as e:
            info["device_error"] = str(e)
        except Exception:
            info["device_error"] = "查设备状态失败，请检查网络或密钥"
    else:
        info["device_error"] = "没配萤石账号：请设置 EZVIZ_AUTH（AppKey&Secret）"
    return jsonify({"ok": True, **info})


# ---- 直播 ----
@app.route("/api/live")
def api_live():
    try:
        live = ezviz.live_address()
    except EzvizError as e:
        return _err(e)
    except Exception:
        return _err("取直播地址失败，请检查网络或密钥")
    if not live.get("hls") and not live.get("hlsHd"):
        return _err("取到了直播地址但没有 HLS 播放地址")
    return jsonify({"ok": True, **live, "expires_in": config.LIVE_EXPIRE_SECONDS})


# ---- 云台 ----
@app.route("/api/ptz", methods=["POST"])
def api_ptz():
    body = request.get_json(silent=True) or {}
    direction = (body.get("direction") or "").strip()
    action = (body.get("action") or "").strip()
    if action == "start":
        try:
            ezviz.ptz_start(direction)
        except EzvizError as e:
            return _err(e)
        return jsonify({"ok": True, "direction": direction, "action": "start"})
    if action == "stop":
        try:
            ezviz.ptz_stop(direction or None)
        except EzvizError as e:
            return _err(e)
        return jsonify({"ok": True, "direction": direction, "action": "stop"})
    return _err("action 只能是 start 或 stop")


@app.route("/api/ptz/preset", methods=["POST"])
def api_ptz_preset():
    body = request.get_json(silent=True) or {}
    action = (body.get("action") or "").strip()
    try:
        if action == "add":
            index = ezviz.preset_add()
            return jsonify({"ok": True, "action": "add", "index": index})
        if action in ("move", "clear"):
            index = body.get("index")
            if index is None or str(index).strip() == "":
                return _err("请填预置点编号")
            if action == "move":
                ezviz.preset_move(index)
            else:
                ezviz.preset_clear(index)
            return jsonify({"ok": True, "action": action, "index": index})
    except EzvizError as e:
        return _err(e)
    except (TypeError, ValueError):
        return _err("预置点编号不对")
    return _err("action 只能是 add、move 或 clear")


# ---- 抓拍 ----
@app.route("/api/capture", methods=["POST"])
def api_capture():
    try:
        pic_url = ezviz.capture()
    except EzvizError as e:
        return _err(e)
    except Exception:
        return _err("抓拍失败，请检查网络或密钥")
    # 下载到服务器再传 COS（照片链接本身有时效，存 COS 才长久）
    result = {"ok": True, "pic_url": pic_url, "cos_key": None, "cos_url": None}
    if not cos_store.configured():
        result["note"] = "没配 COS，照片只返回了萤石的临时链接，没有存档"
        return jsonify(result)
    try:
        req = urllib.request.Request(pic_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        key = "photos/%s/%s.jpg" % (
            datetime.now().strftime("%Y-%m-%d"),
            datetime.now().strftime("%H%M%S"),
        )
        cos_store.upload_bytes(key, data, "image/jpeg")
        result["cos_key"] = key
        result["cos_url"] = cos_store.presigned_url(key)
    except cos_store.CosError as e:
        result["note"] = "照片已抓到，但存 COS 失败：" + str(e) + "；可先点开临时链接看"
    except Exception:
        result["note"] = "照片已抓到，但下载或存 COS 失败；可先点开临时链接看"
    return jsonify(result)


# ---- 录像 ----
@app.route("/api/record/start", methods=["POST"])
def api_record_start():
    try:
        live = ezviz.live_address()
    except EzvizError as e:
        return _err(e)
    except Exception:
        return _err("取直播地址失败，请检查网络或密钥")
    rtmp = live.get("rtmpHd") or live.get("rtmp")
    try:
        info = recorder.start(rtmp)
    except RecordError as e:
        return _err(e)
    return jsonify({"ok": True, **info})


@app.route("/api/record/stop", methods=["POST"])
def api_record_stop():
    try:
        result = recorder.stop()
    except RecordError as e:
        return _err(e)
    return jsonify(result)


@app.route("/api/record/status")
def api_record_status():
    return jsonify({"ok": True, **recorder.status()})


# ---- 图库 ----
@app.route("/api/gallery")
def api_gallery():
    kind = (request.args.get("type") or "all").strip()
    try:
        limit = max(1, min(int(request.args.get("limit") or 50), 200))
    except ValueError:
        limit = 50
    if not cos_store.configured():
        return _err("没配 COS：请设置 COS_BUCKET、COS_REGION、COS_SECRET_ID、COS_SECRET_KEY")
    photos, videos = [], []
    try:
        if kind in ("all", "photos"):
            for item in cos_store.list_objects("photos/", limit):
                item = dict(item)
                item["url"] = cos_store.presigned_url(item["key"])
                item["type"] = "photo"
                photos.append(item)
        if kind in ("all", "videos"):
            for item in cos_store.list_objects("videos/", limit):
                item = dict(item)
                item["url"] = cos_store.presigned_url(item["key"])
                item["type"] = "video"
                videos.append(item)
    except cos_store.CosError as e:
        return _err(e)
    items = sorted(photos + videos, key=lambda x: x["key"], reverse=True)[:limit]
    return jsonify({"ok": True, "items": items, "photos": len(photos), "videos": len(videos)})


if __name__ == "__main__":
    log.info("萤石控制台启动：http://%s:%d（萤石已配：%s，COS 已配：%s）",
             config.HOST, config.PORT,
             config.ezviz_configured(), config.cos_configured())
    try:
        from waitress import serve
        serve(app, host=config.HOST, port=config.PORT)
    except ImportError:
        app.run(host=config.HOST, port=config.PORT, threaded=True)
