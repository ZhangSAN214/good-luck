"""NovelAI 出图（https://image.novelai.net）：只出图，用你自己的 NovelAI 订阅，key 在 .env。

流程：把提示词拆成正向 / 负向 → 填请求体模板 → POST ai/generate-image（Bearer key）
→ 返回的是一个 zip，取里面第一张图（直接回图片的也认）。

请求体模板默认是 ``DEFAULT_BODY``（V4 / V4.5 的写法）；NovelAI 改了接口或换了新模型要别的字段时，
在模型 params 里写 ``body`` 整个替换，不用改代码。模板里的占位符：
    "{{model}}"   路由上写的模型名       "{{prompt}}" / "{{negative}}"  正向 / 负向提示词
    "{{seed}}"    随机种子               "{{width}}" / "{{height}}"     宽高
    "{{steps}}" / "{{scale}}" / "{{sampler}}"  步数 / 提示词相关度 / 采样器
整串就是一个占位符时填原来的类型（数字还是数字）；嵌在字符串里时填文字。

提示词的拆法和本地 ComfyUI 一样：有一行以「negative:」开头时，这行之后是负向、之前是正向。

**不乱花点数**：``free_only``（默认开）时，尺寸超过 ``free_max_pixels`` 或步数超过
``free_max_steps`` 的请求直接拒绝，不发出去。Opus 订阅在这个范围内出图不扣点数（Anlas）；
别的订阅每张都扣点数，圆桌的账本只记美元、记不了点数，所以每张记 0 元。

规则同其他适配器：不重试（失败抛 ProviderError，换模型由调用方负责）；外部错误文本脱敏截断、
用 from None 切断异常链。不支持参考图（角色参考 / 氛围迁移没做）。
"""

from __future__ import annotations

import copy
import io
import re
import zipfile
from collections.abc import Sequence
from typing import Any

import httpx

from roundtable.core.config.schema import ChannelSpec

from ._http import kind_for_status, safe_detail
from .base import ImageOutput, Media, Message, Provider, RawCompletion
from .comfyui import default_seed, split_prompt
from .errors import ErrorKind, ProviderError, UnsupportedCapability
from .registry import register_adapter
from .secrets import Secret

PATH = "ai/generate-image"

# 调用参数（模型 / 路由的 params）里由适配器自己用掉的项
DEFAULTS: dict[str, Any] = {
    "width": 832,
    "height": 1216,
    "steps": 28,
    "scale": 5.0,
    "sampler": "k_euler_ancestral",
    "negative": "",
    "seed": None,  # 不填时按提示词算一个（同一提示词可复现）
    "free_only": True,
    "free_max_pixels": 1024 * 1024,
    "free_max_steps": 28,
    "max_zip_mb": 32,  # 返回的压缩包解开后最多这么大（防压缩炸弹）
    "body": None,  # 整个替换请求体模板
}

DEFAULT_BODY: dict[str, Any] = {
    "input": "{{prompt}}",
    "model": "{{model}}",
    "action": "generate",
    "parameters": {
        "params_version": 3,
        "width": "{{width}}",
        "height": "{{height}}",
        "scale": "{{scale}}",
        "sampler": "{{sampler}}",
        "steps": "{{steps}}",
        "seed": "{{seed}}",
        "n_samples": 1,
        "ucPreset": 0,
        "qualityToggle": True,
        "noise_schedule": "karras",
        "cfg_rescale": 0,
        "dynamic_thresholding": False,
        "legacy": False,
        "legacy_v3_extend": False,
        "add_original_image": True,
        "negative_prompt": "{{negative}}",
        "v4_prompt": {
            "caption": {"base_caption": "{{prompt}}", "char_captions": []},
            "use_coords": False,
            "use_order": True,
        },
        "v4_negative_prompt": {
            "caption": {"base_caption": "{{negative}}", "char_captions": []},
            "legacy_uc": False,
        },
    },
}

_PLACEHOLDER = re.compile(r"\{\{\s*([a-z_0-9]+)\s*\}\}")


def fill(template: Any, values: dict[str, Any]) -> Any:
    """填占位符。整串是一个占位符 → 原来的类型；嵌在字符串里 → 文字。没有值的占位符报 KeyError。"""
    if isinstance(template, dict):
        return {k: fill(v, values) for k, v in template.items()}
    if isinstance(template, list):
        return [fill(v, values) for v in template]
    if not isinstance(template, str):
        return template
    whole = _PLACEHOLDER.fullmatch(template.strip())
    if whole:
        return values[whole.group(1)]
    return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), template)


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def first_image(data: bytes, max_bytes: int) -> Media | None:
    """响应体 → 第一张图。直接是图片就用它；是 zip 就取里面第一张（按文件名排序）。"""
    mime = sniff(data)
    if mime:
        return Media("image", mime, data)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in sorted(archive.infolist(), key=lambda i: i.filename):
                if info.is_dir() or info.file_size > max_bytes:
                    continue
                with archive.open(info) as member:
                    body = member.read(max_bytes + 1)
                if len(body) > max_bytes:
                    continue
                found = sniff(body)
                if found:
                    return Media("image", found, body)
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError):
        return None
    return None


def _error_text(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text
    if isinstance(body, dict) and body.get("message"):
        return str(body["message"])
    return response.text


@register_adapter("novelai")
class NovelAIProvider(Provider):
    def __init__(
        self,
        channel: str,
        spec: ChannelSpec,
        key: Secret | None,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(channel)
        headers = {"Content-Type": "application/json", "Accept": "*/*"}
        if key is not None:
            headers["Authorization"] = f"Bearer {key.reveal()}"
        self._secrets = [key.reveal()] if key else []
        self._extra_body = dict(spec.extra_body)
        self._client = httpx.AsyncClient(
            base_url=spec.base_url.rstrip("/") + "/",
            headers=headers,
            timeout=timeout_s,
            transport=transport,
        )

    def _error(self, kind: ErrorKind, detail: str = "", **kw: Any) -> ProviderError:
        return ProviderError(kind, self.channel, safe_detail(detail, self._secrets), **kw)

    async def complete(
        self, model: str, messages: Sequence[Message], params: dict[str, Any]
    ) -> RawCompletion:
        raise UnsupportedCapability(f"{self.channel} 只能出图")

    def build_body(self, model: str, prompt: str, params: dict[str, Any]) -> dict[str, Any]:
        """请求体（不发请求；超出不扣点数的范围时抛 BAD_REQUEST）。"""
        opts = {**DEFAULTS, **{k: v for k, v in params.items() if k in DEFAULTS}}
        width, height, steps = int(opts["width"]), int(opts["height"]), int(opts["steps"])
        if opts["free_only"] and (
            width * height > int(opts["free_max_pixels"]) or steps > int(opts["free_max_steps"])
        ):
            raise self._error(
                ErrorKind.BAD_REQUEST,
                f"{width}×{height}、{steps} 步超出了不扣点数的范围（要画就把 free_only 关掉）",
            )
        positive, negative = split_prompt(prompt, str(opts["negative"]))
        seed = opts["seed"]
        values = {
            "model": model,
            "prompt": positive,
            "negative": negative,
            "seed": default_seed(positive, negative) if seed is None else int(seed),
            "width": width,
            "height": height,
            "steps": steps,
            "scale": float(opts["scale"]),
            "sampler": str(opts["sampler"]),
        }
        template = opts["body"] if isinstance(opts["body"], dict) else DEFAULT_BODY
        try:
            body = fill(copy.deepcopy(template), values)
        except KeyError as exc:
            raise self._error(
                ErrorKind.BAD_REQUEST, f"请求体模板里有不认识的占位符 {exc}"
            ) from None
        return {**body, **self._extra_body}

    async def generate_image(
        self,
        model: str,
        prompt: str,
        params: dict[str, Any],
        images: Sequence[Media] = (),
        api: str = "chat",
    ) -> ImageOutput:
        body = self.build_body(model, prompt, params)
        try:
            response = await self._client.post(PATH, json=body)
        except httpx.TimeoutException:
            raise self._error(ErrorKind.TIMEOUT) from None
        except httpx.TransportError as exc:
            raise self._error(ErrorKind.NETWORK, type(exc).__name__) from None
        if response.status_code >= 400:
            raise self._error(
                kind_for_status(response.status_code),
                _error_text(response),
                status=response.status_code,
            ) from None
        limit = int(float(params.get("max_zip_mb", DEFAULTS["max_zip_mb"])) * 1024 * 1024)
        image = first_image(response.content, limit)
        if image is None:
            raise self._error(ErrorKind.INVALID_RESPONSE, "返回里没有图片")
        return ImageOutput((image,), cost_usd=0.0)
