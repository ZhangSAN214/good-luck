"""NovelAI 出图适配器：假 HTTP（httpx.MockTransport），不联网、不需要订阅。"""

from __future__ import annotations

import io
import json
import zipfile

import httpx
import pytest

from roundtable.core.providers import (
    ErrorKind,
    Message,
    ProviderError,
    UnsupportedCapability,
    adapter_names,
)
from roundtable.core.providers.novelai import NovelAIProvider, fill, first_image
from roundtable.core.providers.secrets import Secret

from .conftest import channel

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
KEY = "pst-" + "k" * 40


def zipped(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buf.getvalue()


def provider(handler, **kw) -> NovelAIProvider:
    spec = channel("novelai", "direct", base_url="https://image.example.test", **kw)
    return NovelAIProvider("novelai", spec, Secret(KEY), 30, transport=httpx.MockTransport(handler))


def test_registered_and_helpers():
    assert "novelai" in adapter_names()
    assert fill({"a": "{{seed}}", "b": ["x {{prompt}} y"], "c": 3}, {"seed": 7, "prompt": "p"}) == {
        "a": 7,
        "b": ["x p y"],
        "c": 3,
    }
    with pytest.raises(KeyError):
        fill("{{nope}}", {})
    assert first_image(PNG, 1000).mime == "image/png"
    assert first_image(zipped({"b.txt": b"hi", "image_0.png": PNG}), 1000).data == PNG
    assert first_image(zipped({"image_0.png": PNG}), 10) is None  # 太大的不要
    assert first_image(b"not a zip", 1000) is None


async def test_generates_from_zip_and_sends_expected_request():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=zipped({"image_0.png": PNG}))

    out = await provider(handler).generate_image(
        "nai-x", "1girl, park\nnegative: lowres", {"width": 832, "height": 1216, "seed": 5}
    )
    assert out.images[0].data == PNG and out.cost_usd == 0.0
    (request,) = seen
    assert request.url.path == "/ai/generate-image"
    assert request.headers["authorization"] == "Bearer " + KEY
    body = json.loads(request.content)
    assert (
        body["model"] == "nai-x" and body["input"] == "1girl, park" and body["action"] == "generate"
    )
    p = body["parameters"]
    assert (p["width"], p["height"], p["steps"], p["seed"], p["n_samples"]) == (832, 1216, 28, 5, 1)
    assert p["negative_prompt"] == "lowres"
    assert p["v4_prompt"]["caption"]["base_caption"] == "1girl, park"
    assert p["v4_negative_prompt"]["caption"]["base_caption"] == "lowres"


async def test_default_negative_seed_is_stable_and_body_template_can_be_replaced():
    p = provider(lambda r: httpx.Response(200, content=PNG), extra_body={"x": 1})
    a = p.build_body("m", "cat", {"negative": "bad"})
    b = p.build_body("m", "cat", {"negative": "bad"})
    assert a == b and a["parameters"]["negative_prompt"] == "bad" and a["x"] == 1
    custom = p.build_body("m", "cat", {"body": {"q": "{{prompt}}", "w": "{{width}}"}})
    assert custom == {"q": "cat", "w": 832, "x": 1}
    with pytest.raises(ProviderError) as err:
        p.build_body("m", "cat", {"body": {"q": "{{what}}"}})
    assert err.value.kind is ErrorKind.BAD_REQUEST


async def test_free_only_refuses_before_sending():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=PNG)

    p = provider(handler)
    for params in ({"width": 1536, "height": 1024}, {"steps": 40}):
        with pytest.raises(ProviderError) as err:
            await p.generate_image("m", "cat", params)
        assert err.value.kind is ErrorKind.BAD_REQUEST
    assert calls == []
    await p.generate_image("m", "cat", {"steps": 40, "free_only": False})
    assert calls == [1]


@pytest.mark.parametrize(
    "status, kind",
    [
        (401, ErrorKind.AUTH),
        (402, ErrorKind.QUOTA),
        (429, ErrorKind.RATE_LIMIT),
        (500, ErrorKind.SERVER),
    ],
)
async def test_http_errors_are_classified_and_do_not_leak_key(status, kind):
    def handler(request):
        return httpx.Response(status, json={"statusCode": status, "message": f"nope {KEY}"})

    with pytest.raises(ProviderError) as err:
        await provider(handler).generate_image("m", "cat", {})
    assert err.value.kind is kind and err.value.status == status
    assert KEY not in str(err.value) and err.value.__cause__ is None


async def test_network_timeout_and_empty_response():
    def boom(request):
        raise httpx.ConnectError("x " + KEY)

    with pytest.raises(ProviderError) as err:
        await provider(boom).generate_image("m", "cat", {})
    assert err.value.kind is ErrorKind.NETWORK and KEY not in str(err.value)

    def slow(request):
        raise httpx.ReadTimeout("t")

    with pytest.raises(ProviderError) as err:
        await provider(slow).generate_image("m", "cat", {})
    assert err.value.kind is ErrorKind.TIMEOUT
    with pytest.raises(ProviderError) as err:
        await provider(lambda r: httpx.Response(200, content=b"{}")).generate_image("m", "c", {})
    assert err.value.kind is ErrorKind.INVALID_RESPONSE


async def test_text_completion_unsupported():
    with pytest.raises(UnsupportedCapability):
        await provider(lambda r: httpx.Response(200)).complete("m", [Message("user", "hi")], {})
