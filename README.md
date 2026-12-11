# 萤石摄像头控制台

在网页上看家里萤石摄像头的实时画面、转云台、抓拍、手动录像。
照片和录像都存在你自己的腾讯云 COS 桶里，页面上能直接回看。

适合萤石 C6CN（已验证型号 CS-C6CN-3H3WF），其他萤石云台机一般也能用。

## 能干什么

| 功能 | 说明 |
| --- | --- |
| 看直播 | 打开页面自动播，高清 / 标清可切，HLS 播放 |
| 云台控制 | 按住方向键转动，松开即停；支持放大 / 缩小 |
| 预置点 | 保存当前位置，之后一点就转过去，也能删除 |
| 抓拍 | 点一下抓一张，存到 COS 的 `photos/日期/` 下 |
| 手动录像 | 点开始、点停止，只录这一段，停下后自动传到 COS 的 `videos/日期/` 下 |
| 图库 | 照片和录像按日期排好，点开就能看 |

## 需要准备的东西

1. **萤石开放平台的 AppKey 和 Secret**：登录 https://open.ys7.com ，进“我的应用”，点进应用看“应用信息”里的 AppKey 和 Secret，拼成 `AppKey&Secret`。
2. **腾讯云 COS 的桶和密钥**：
   - 桶：在腾讯云控制台 → 对象存储 → 存储桶列表，记下桶名（格式是 `桶名-APPID`，例如 `example-1250000000`）和地域（例如 `ap-guangzhou`）。
   - 密钥：腾讯云控制台 → 访问管理 → 访问密钥 → API 密钥管理，新建一个，记下 SecretId 和 SecretKey。建议只给这个密钥开 COS 读写权限，不要用主账号的大密钥。
3. **一台能一直开着的服务器**（比如你跑青龙的那台腾讯云服务器），上面要装 Python 3.10+，录像还要装 ffmpeg。

## 部署

先把代码传到服务器上，再按下面两种方法选一种。

### 方法一：Docker（推荐）

```bash
cd ezviz-console
cp .env.example .env
# 编辑 .env，把 EZVIZ_AUTH、COS_BUCKET、COS_REGION、COS_SECRET_ID、COS_SECRET_KEY 填好
nano .env
docker compose up -d
```

然后打开 `http://服务器IP:5000` 就能用。

### 方法二：直接跑

```bash
cd ezviz-console
cp .env.example .env
# 编辑 .env，填好变量
nano .env
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# 录像需要 ffmpeg，没装的话先装：Debian/Ubuntu 用 apt install ffmpeg
.venv/bin/python app.py
```

想让它一直跑、开机自启，用 systemd：

```bash
sudo cp ezviz-console.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ezviz-console
# 看日志：sudo journalctl -u ezviz-console -f
```

注意：`ezviz-console.service` 里默认路径是 `/opt/ezviz-console`，代码放别处的话改一下里面的两行路径。

## 环境变量

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `EZVIZ_AUTH` | 是 | 萤石 AppKey 和 Secret，格式 `AppKey&Secret` |
| `EZVIZ_DEVICE_SERIAL` | 否 | 摄像头序列号，不填就用账号下第一台在线的 |
| `EZVIZ_CHANNEL_NO` | 否 | 通道号，默认 1 |
| `COS_BUCKET` | 是 | COS 桶名，格式 `桶名-APPID` |
| `COS_REGION` | 是 | 桶的地域，如 `ap-guangzhou` |
| `COS_SECRET_ID` | 是 | 腾讯云访问密钥 SecretId |
| `COS_SECRET_KEY` | 是 | 腾讯云访问密钥 SecretKey |
| `COS_URL_EXPIRE` | 否 | 图库链接有效期（秒），默认 3600 |
| `HOST` / `PORT` | 否 | 监听地址和端口，默认 `0.0.0.0:5000` |
| `CONSOLE_USER` / `CONSOLE_PASS` | 否 | 页面登录账号密码，两个都填才开启 |

## 怎么用

1. 打开页面，顶上显示“● 在线”就是通了；显示别的状态时按页面提示检查。
2. 直播自动开始播。卡的话点右上角切“标清”。
3. 云台：按住方向键转，松开就停；中间的 ■ 是停止。
4. 预置点：先把镜头转到想记的位置，点“保存当前位置为预置点”，会告诉你编号；以后在输入框填编号点“转到该预置点”。
5. 抓拍：点“抓拍一张”，照片存进 COS，图库里马上能看到。
6. 录像：点“开始录像”，红点和计时会出现；点“停止录像”，文件自动传到 COS，本地的删掉。录像中途关页面也没关系，录像在服务器上继续跑，再打开页面点停止就行。

## 注意事项

- **密钥只放服务器上**：AppKey、Secret、COS 密钥都只写在服务器的 `.env` 里，浏览器里看不到它们；`.env` 不要传到 GitHub，仓库里只有 `.env.example`。
- **页面要放到公网的话建议设密码**：在 `.env` 里填 `CONSOLE_USER` 和 `CONSOLE_PASS`，打开页面就要先登录。
- **直播有延迟**：HLS 直播一般延迟 10 秒以上，是正常的；想看低延迟画面请用萤石云 App。
- **直播地址 24 小时过期**：页面每次打开都会重新取最新的，不用管。
- **COS 会产生费用**：按存储量和流量计费，平时看看照片、录几段都是小钱；录像别录太长。
- **录像要装 ffmpeg**：Docker 部署自带；直接部署的话服务器上要先装好 ffmpeg，不然点开始录像会报错。
- **录像只录手动那一段**：不做 24 小时录像；录像时服务器要一直开着，关机或重启会断掉当前这段。
- **图库链接 1 小时有效**：过期了刷新页面就能重新打开。

## 出问题先看这里

| 现象 | 可能原因 |
| --- | --- |
| 页面顶上显示“未配置萤石账号” | `.env` 里没填 `EZVIZ_AUTH`，或填完没重启服务 |
| 显示“换 Token 失败” | AppKey 或 Secret 填错了，重新核对 |
| 显示“账号下没有在线的摄像头” | 摄像头断电或断网了，先在萤石云 App 里确认能看 |
| 直播一直转圈 | 摄像头离线，或服务器到萤石的网络不通；点“刷新直播”重试 |
| 云台按了没反应 | 先等 10 秒再看：直播延迟约 10 秒，转完要过一会儿才能在画面里看到；轻点一下只转约 1 秒，别急着连点。摄像头可能正在被萤石云 App 控制，等一会儿再试；也可能是方向值不对，见下面“还没核实的地方” |
| 抓拍 / 录像提示没配 COS | `.env` 里 `COS_BUCKET`、`COS_REGION`、`COS_SECRET_ID`、`COS_SECRET_KEY` 四个都要填 |
| 点开始录像报错“拿不到直播地址” | 直播本身没取到地址，先看直播那几行；录像和看直播用同一路 HLS 地址 |
| 点开始录像报错没装 ffmpeg | 服务器上装一下 ffmpeg（`apt install ffmpeg`），Docker 部署不会有这个问题 |
| 图库是空的 | 先抓拍一张或录一段；也可能是 COS 桶名或地域填错了 |

## 还没核实的地方（第一次用时留意）

以下几处是按萤石开放平台的公开资料和常见写法做的，接口地址本身已核对过，
但没有拿真机逐项跑过，第一次用时如果表现不对，按这里对照：

- **云台方向值**：上 0、下 1、左 2、右 3、左上 4、左下 5、右上 6、右下 7、放大 8、缩小 9。
  如果按“上”结果镜头往下走，就是这个对应关系不对，告诉我，我来改。
- **云台速度**：默认 1（0 慢 / 1 中 / 2 快），可在 `.env` 里加 `EZVIZ_PTZ_SPEED=0` 或 `2` 改。
- **开通直播的方式**：第一次取直播地址失败时，程序会先调“开通直播”再取一次；
  如果你的账号下直播早就开通过，这一步不会有任何影响。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `app.py` | 服务主程序，所有接口都在这里 |
| `ezviz.py` | 调萤石开放平台（换 Token、直播、云台、抓拍、预置点） |
| `cos_store.py` | 存取腾讯云 COS（上传、列表、临时链接） |
| `recorder.py` | 手动录像：ffmpeg 拉流、停止后传 COS |
| `config.py` | 读环境变量和 `.env` |
| `templates/index.html`、`static/` | 页面、样式和前端脚本 |
| `requirements.txt` | Python 依赖 |
| `Dockerfile`、`docker-compose.yml` | Docker 部署 |
| `ezviz-console.service` | systemd 开机自启（直接部署用） |
| `.env.example` | 配置模板，照着填 |
