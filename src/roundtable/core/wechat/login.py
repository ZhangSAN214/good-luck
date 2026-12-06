"""官方 ClawBot 的扫码登录（``roundtable wechat-login``，docs/WECHAT.md）。

流程：要一个二维码 → 你用微信扫、在手机上确认 → 拿到登录信息存进 ``data/wechat_ilink.json``。
状态：wait 等扫码 / scaned 已扫等确认 / need_verifycode 要输手机上的数字 /
scaned_but_redirect 换节点 / expired 二维码过期（自动换新的，最多 ``MAX_REFRESH`` 次）/
confirmed 成功。
圆桌不经手你的微信账号密码；登录信息只存本机。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from roundtable.core.wechat.ilink import LOGIN_FIELDS, IlinkApi, IlinkError, IlinkStore

BOT_TYPE = "3"  # ClawBot
MAX_REFRESH = 3
POLL_S = 40.0  # 状态接口服务器最多挂 35 秒


class LoginFailed(RuntimeError):
    """没登上（超时、二维码换了太多次、接口报错）。"""


async def login(
    api: IlinkApi,
    store: IlinkStore,
    *,
    show: Callable[[str], None],
    say: Callable[[str], None],
    ask_code: Callable[[], str] | None = None,
    wait_s: float = 480.0,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> dict[str, str]:
    """扫码登录，成功后写入 store 并返回登录信息（不含在任何输出里）。

    show(二维码内容) 把二维码给用户看；say(一句话) 报进度。
    """
    pause = sleep or asyncio.sleep
    entry = api.rules.ilink_base
    deadline = clock() + wait_s
    refreshes = 0
    host = entry
    qrcode = await _new_qr(api, entry, show)
    code = ""
    told_scanned = False
    while clock() < deadline:
        params = {"qrcode": qrcode}
        if code:
            params["verify_code"] = code
        try:
            data = await api.get(host, "get_qrcode_status", params, timeout=POLL_S)
        except TimeoutError:
            continue  # 没人扫：接着等
        except IlinkError as exc:
            raise LoginFailed(str(exc)) from None
        status = str(data.get("status") or "wait")
        if status == "confirmed":
            info = {k: str(data.get(k) or "") for k in LOGIN_FIELDS}
            if not info["bot_token"] or not info["ilink_user_id"]:
                raise LoginFailed("微信没给登录信息")
            info["baseurl"] = info["baseurl"] or entry
            store.save_login(info)
            return info
        if status == "scaned":
            if not told_scanned:
                say("扫到了，请在手机上点确认。")
                told_scanned = True
        elif status == "need_verifycode":
            if ask_code is None:
                raise LoginFailed("微信要验证码，但这里没法输入")
            code = ask_code().strip()
        elif status == "scaned_but_redirect":
            target = str(data.get("redirect_host") or "")
            if not _trusted_host(target):
                raise LoginFailed("微信给的节点地址不对")
            host = f"https://{target}"
            continue
        elif status in ("expired", "verify_code_blocked"):
            refreshes += 1
            if refreshes > MAX_REFRESH:
                raise LoginFailed("二维码过期太多次，重新运行一次")
            say("二维码过期了，换一张新的：")
            host, code, told_scanned = entry, "", False
            qrcode = await _new_qr(api, entry, show)
            continue
        await pause(1.0)  # 服务器没挂住请求时也不连着打接口
    raise LoginFailed("等太久了，没登上；重新运行一次")


def _trusted_host(host: str) -> bool:
    """换节点只认腾讯微信的域名（不跟着别处给的地址走）。"""
    host = host.strip().lower()
    ok = all(c.isalnum() or c in ".-" for c in host)
    return bool(host) and ok and (host == "weixin.qq.com" or host.endswith(".weixin.qq.com"))


async def _new_qr(api: IlinkApi, entry: str, show: Callable[[str], None]) -> str:
    try:
        data: dict[str, Any] = await api.post(
            f"{entry}", f"get_bot_qrcode?bot_type={BOT_TYPE}", {"local_token_list": []}, None
        )
    except TimeoutError:
        raise LoginFailed("要二维码超时，检查网络后再试") from None
    except IlinkError as exc:
        raise LoginFailed(str(exc)) from None
    qrcode = str(data.get("qrcode") or "")
    content = str(data.get("qrcode_img_content") or "")
    if not qrcode or not content:
        raise LoginFailed("微信没给二维码")
    show(content)
    return qrcode
