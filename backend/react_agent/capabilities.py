import json
import logging
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from ipaddress import ip_address
from os import environ
from pathlib import Path
from ssl import SSLCertVerificationError
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx

DEEPSEEK_KEY_FILE = Path(__file__).resolve().parents[2] / "config" / "deepseek-api-key"
DASHSCOPE_KEY_FILE = DEEPSEEK_KEY_FILE.with_name("dashscope-api-key")
DASHSCOPE_URL = "https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1/chat/completions"
DASHSCOPE_TIMEOUT = httpx.Timeout(connect=8, read=75, write=20, pool=8)
DASHSCOPE_LOG = logging.getLogger("uvicorn.error.pisces.dashscope")
MAX_PROVIDER_RESPONSE = 2 * 1024 * 1024


def deepseek_api_key() -> str:
    return configured_key("DEEPSEEK_API_KEY", DEEPSEEK_KEY_FILE)


def dashscope_api_key() -> str:
    return configured_key("DASHSCOPE_API_KEY", DASHSCOPE_KEY_FILE)


def configured_key(variable: str, filename: Path) -> str:
    key = environ.get(variable, "").strip()
    if key:
        return key
    try:
        return filename.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


class ToolError(Exception):
    def __init__(self, message: str, code: str = "TOOL_ERROR", details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.details = details


def deepseek_request(path: str, payload: dict) -> dict:
    key = deepseek_api_key()
    if not key:
        raise ToolError("服务端尚未设置 DEEPSEEK_API_KEY。", "AUTH_REQUIRED")
    return provider_request("https://api.deepseek.com" + path, payload, key, "DeepSeek")


def dashscope_chat(payload: dict) -> dict:
    key = dashscope_api_key()
    if not key:
        raise ToolError("服务端尚未设置 DASHSCOPE_API_KEY。", "AUTH_REQUIRED")
    body = json.dumps(payload).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    with httpx.Client(timeout=DASHSCOPE_TIMEOUT, follow_redirects=False) as client:
        for attempt in range(2):
            started = monotonic()
            info = {"model": payload.get("model"), "request_bytes": len(body),
                    "retry_count": attempt, "phase": "connect"}
            retry = None
            error = None
            waiting_at = None

            def trace(event, _):
                nonlocal waiting_at
                elapsed = round((monotonic() - started) * 1000)
                if event.endswith(".send_request_headers.started"):
                    info.update(phase="write_request", connect_ms=elapsed)
                elif event.endswith(".receive_response_headers.started"):
                    waiting_at = elapsed
                    info.update(phase="wait_headers")

            try:
                with client.stream("POST", DASHSCOPE_URL, content=body, headers=headers,
                                   extensions={"trace": trace}) as response:
                    info.update(http_status=response.status_code, headers_ms=round((monotonic() - started) * 1000))
                    if waiting_at is not None:
                        info["response_wait_ms"] = info["headers_ms"] - waiting_at
                    request_id = (response.headers.get("x-request-id") or response.headers.get("x-dashscope-request-id")
                                  or response.headers.get("x-acs-request-id"))
                    if request_id and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", request_id):
                        info["request_id"] = request_id
                    if not response.is_success:
                        info["phase"] = "http_response"
                        error, retry = dashscope_http_error(response)
                    else:
                        info["phase"] = "read_body"
                        data = bytearray()
                        for chunk in response.iter_bytes(chunk_size=65536):
                            data.extend(chunk)
                            if len(data) > MAX_PROVIDER_RESPONSE:
                                raise ToolError("阿里云百炼响应超过大小限制。", "RESPONSE_LIMIT")
                        info["read_body_ms"] = round((monotonic() - started) * 1000) - info["headers_ms"]
                        info["phase"] = "decode_response"
                        result = json.loads(data)
                        if not isinstance(result, dict):
                            raise ValueError("Expected JSON object")
            except (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError) as exc:
                info["phase"] = "connect"
                cause = exc
                while cause is not None and not isinstance(cause, SSLCertVerificationError):
                    cause = cause.__cause__
                if cause is not None:
                    error = ToolError("阿里云百炼 TLS 证书校验失败。", "TLS_ERROR")
                elif isinstance(exc, httpx.ConnectTimeout):
                    error = ToolError("阿里云百炼建立连接超时（8 秒）。", "CONNECT_TIMEOUT")
                    retry = 1
                else:
                    error = ToolError("无法连接阿里云百炼。", "CONNECT_ERROR")
                    retry = 1
            except httpx.ReadTimeout:
                if "http_status" not in info:
                    info["phase"] = "wait_headers"
                error = ToolError("等待阿里云百炼响应超时（75 秒）。", "READ_TIMEOUT")
            except httpx.WriteTimeout:
                info["phase"] = "write_request"
                error = ToolError("向阿里云百炼发送请求超时（20 秒）。", "WRITE_TIMEOUT")
            except httpx.RequestError:
                error = ToolError("与阿里云百炼的请求中断。", "REQUEST_INTERRUPTED")
            except ToolError as exc:
                error = exc
            except ValueError:
                error = ToolError("阿里云百炼响应无法读取。", "INVALID_RESPONSE")

            info["elapsed_ms"] = round((monotonic() - started) * 1000)
            if error is None:
                info["phase"] = "complete"
                DASHSCOPE_LOG.info("百炼请求 %s", json.dumps(info, ensure_ascii=False))
                return {**result, "_provider_diagnostics": info}
            info["error_code"] = error.code
            info["will_retry"] = attempt == 0 and retry is not None
            DASHSCOPE_LOG.warning("百炼请求 %s", json.dumps(info, ensure_ascii=False))
            if not info["will_retry"]:
                raise ToolError(str(error), error.code, info) from None
            sleep(retry)


def dashscope_http_error(response: httpx.Response):
    status = response.status_code
    code, message = {
        401: ("AUTH_REQUIRED", "阿里云百炼拒绝了该 API Key。"),
        402: ("INSUFFICIENT_BALANCE", "阿里云百炼余额不足。"),
        403: ("REQUEST_DENIED", "阿里云百炼拒绝了此请求，请核对模型访问权限。"),
        429: ("RATE_LIMITED", "阿里云百炼请求受到限流，请稍后再试。"),
        504: ("UPSTREAM_TIMEOUT", "阿里云百炼上游请求超时（HTTP 504）。"),
    }.get(status, ("UPSTREAM_ERROR" if status >= 500 else "REQUEST_FAILED",
                   f"阿里云百炼请求失败（HTTP {status}）。"))
    delay = 1 if status in {429, 502, 503, 504} else None
    if status == 429 and (value := response.headers.get("retry-after", "").strip()):
        try:
            if value.isascii() and value.isdecimal():
                delay = int(value)
            else:
                deadline = parsedate_to_datetime(value)
                delay = max(0, (deadline - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            delay = 1
        if delay > 10:
            delay = None
    return ToolError(message, code), delay


def provider_request(url: str, payload: dict, key: str, provider: str) -> dict:
    started = monotonic()
    info = {"phase": "connect"}
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    def trace(event, _):
        if event.endswith(".send_request_headers.started"):
            info["phase"] = "write_request"
        elif event.endswith(".receive_response_headers.started"):
            info["phase"] = "wait_headers"

    def failure(code, message):
        info["elapsed_ms"] = round((monotonic() - started) * 1000)
        return ToolError(f"{provider} {message}", code, info)

    try:
        with httpx.Client(timeout=20, follow_redirects=False) as client:
            with client.stream("POST", url, json=payload, headers=headers, extensions={"trace": trace}) as response:
                status = response.status_code
                info["http_status"] = status
                request_id = response.headers.get("x-request-id")
                if request_id and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", request_id):
                    info["request_id"] = request_id
                if not response.is_success:
                    info["phase"] = "http_response"
                    code, message = {
                        401: ("AUTH_REQUIRED", "拒绝了该 API Key。"),
                        402: ("INSUFFICIENT_BALANCE", "余额不足。"),
                        403: ("REQUEST_DENIED", "拒绝了此请求。"),
                        429: ("RATE_LIMITED", "请求受到限流（HTTP 429）。"),
                        504: ("UPSTREAM_TIMEOUT", "上游请求超时（HTTP 504）。"),
                    }.get(status, ("UPSTREAM_ERROR" if status >= 500 else "REQUEST_FAILED",
                                   f"请求失败（HTTP {status}）。"))
                    raise failure(code, message)
                info["phase"] = "read_body"
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    body.extend(chunk)
                    if len(body) > MAX_PROVIDER_RESPONSE:
                        raise failure("RESPONSE_LIMIT", "响应超过大小限制。")
                info["phase"] = "decode_response"
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise ValueError("Expected JSON object")
    except httpx.ConnectTimeout:
        info["phase"] = "connect"
        raise failure("CONNECT_TIMEOUT", "建立连接超时（20 秒）。") from None
    except (httpx.ConnectError, httpx.ProxyError) as exc:
        info["phase"] = "connect"
        cause = exc
        while cause is not None and not isinstance(cause, SSLCertVerificationError):
            cause = cause.__cause__
        if cause is not None:
            raise failure("TLS_ERROR", "TLS 证书校验失败。") from None
        raise failure("CONNECT_ERROR", "无法建立连接。") from None
    except httpx.ReadTimeout:
        if "http_status" not in info:
            info["phase"] = "wait_headers"
        raise failure("READ_TIMEOUT", "等待响应超时（20 秒）。") from None
    except httpx.WriteTimeout:
        info["phase"] = "write_request"
        raise failure("WRITE_TIMEOUT", "发送请求超时（20 秒）。") from None
    except httpx.RequestError:
        raise failure("REQUEST_INTERRUPTED", "请求连接中断。") from None
    except (ValueError, UnicodeError):
        raise failure("INVALID_RESPONSE", "响应无法读取。") from None
    info["elapsed_ms"] = round((monotonic() - started) * 1000)
    return {**data, "_provider_diagnostics": info}


def public_url(url: str) -> bool:
    if any(char.isspace() or ord(char) < 32 for char in url) or "\\" in url:
        return False
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        if (
            parsed.scheme not in {"http", "https"} or not hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in {None, 80, 443}
        ):
            return False
    except ValueError:
        return False
    host = hostname.rstrip(".")
    try:
        address = ip_address(host)
        return address.is_global and not address.is_multicast
    except ValueError:
        suffix = host.rpartition(".")[2]
        return (
            "." in host and suffix and (suffix.isalpha() or suffix.startswith("xn--"))
            and suffix not in {"localhost", "local", "internal", "test"}
        )


def web_search(query: str) -> dict:
    if not query.strip():
        raise ToolError("请输入搜索词。", "INVALID_ARGUMENTS")
    response = deepseek_request("/v1/tools/search", {"query": query.strip(), "count": 5})
    items = response.get("results")
    if not isinstance(items, list):
        raise ToolError("检索服务返回的结果格式不符。", "INVALID_RESPONSE")
    sources = []
    for item in items[:5]:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str) or not public_url(url):
            continue
        sources.append({
            "title": str(item.get("title") or url)[:250],
            "url": url,
            "summary": str(item.get("summary") or item.get("snippet") or "")[:900],
            "date": item.get("date"),
        })
    return {"sources": sources, "outcome": "results" if sources else "no_matches"}


def web_fetch(url: str) -> dict:
    if not public_url(url):
        raise ToolError("只接受公开的 HTTP(S) 网页链接。", "INVALID_URL")
    response = deepseek_request("/v1/tools/fetch", {"url": url})
    body = response.get("content")
    if not isinstance(body, str) or not body.strip():
        raise ToolError("未取得可读的网页正文。", "PAGE_UNAVAILABLE")
    return {"sources": [{
        "title": str(response.get("title") or url)[:250],
        "url": url,
        "content": body[:12000],
        "truncated": len(body) > 12000,
    }]}
