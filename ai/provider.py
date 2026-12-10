"""Qwen 兼容 API Provider（组员1 · D1，抽取自 AlgoVerse `backend/app/ai/provider.py`）。

只做 HTTP 调用、超时/非 2xx/无效 JSON 处理与脱敏记录；
不做算法执行、不做工具调度、不做会话状态管理、不写数据库。

抽取时相对 AlgoVerse 的改动只有三处：
1. `from app.ai import errors` → `from ai import errors`（PathPilot 的包布局）；
2. 模块文档与版本号改为 PathPilot 语义；
3. 保持其余逻辑与函数签名不变，便于两个项目共用同一套调用纪律。

环境变量（与 AlgoVerse 同名，便于复用既有 .env）：
QWEN_BASE_URL / QWEN_MODEL / QWEN_API_KEY / QWEN_TIMEOUT / QWEN_TEMPERATURE
接口格式：OpenAI 兼容 POST {base_url}/chat/completions
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

import httpx
from typing_extensions import Self

from ai import errors
from ai.agent_protocol import AgentModelResponse, parse_agent_message, tool_validators

PROVIDER_VERSION = "pathpilot-1.1.0"
logger = logging.getLogger(__name__)
ENV_BASE_URL = "QWEN_BASE_URL"
ENV_MODEL = "QWEN_MODEL"
ENV_API_KEY = "QWEN_API_KEY"
ENV_TIMEOUT = "QWEN_TIMEOUT"
ENV_TEMPERATURE = "QWEN_TEMPERATURE"
ENV_FILE_NAME = ".env"
_DOTENV_LOADED = False


def load_dotenv(reload: bool = False) -> Path | None:
    """从当前目录向上、再从模块路径向上查找 .env，载入未设置的环境变量。

    系统环境变量优先，.env 不覆盖已显式设置的变量；找不到文件时不报错。
    """
    global _DOTENV_LOADED
    if _DOTENV_LOADED and not reload:
        return None
    _DOTENV_LOADED = True

    candidates: list[Path] = []
    starts = [Path.cwd().resolve(), Path(__file__).resolve().parent]
    for start in starts:
        for parent in [start] + list(start.parents)[:5]:
            candidates.append(parent / ENV_FILE_NAME)

    seen = set()
    for path in candidates:
        key = str(path)
        if key in seen or not path.is_file():
            continue
        seen.add(key)
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].lstrip()
            if "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if name and value and name not in os.environ:
                os.environ[name] = value
        return path
    return None


def mask_secret(text: str) -> str:
    """对 Bearer Token 与常见 Key 形式做掩码。"""
    if not text:
        return text
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{6,}", r"\1***MASKED***", text)
    text = re.sub(
        r"(?i)(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._\-]{6,}",
        r"\1***MASKED***",
        text,
    )
    # 内联 sk-xxxxxxxx 形式的 Key（如用户提示词里粘贴的凭据）
    return re.sub(r"sk-[A-Za-z0-9._\-]{6,}", "sk-***MASKED***", text)


def new_request_id() -> str:
    return str(uuid.uuid4())


@dataclass(frozen=True)
class ProviderConfig:
    base_url: str
    model: str
    api_key: str | None = None
    timeout: float = 30.0
    temperature: float = 0.0

    @classmethod
    def from_env(cls) -> "ProviderConfig":
        load_dotenv()
        return cls(
            base_url=os.environ.get(ENV_BASE_URL, "").rstrip("/"),
            model=os.environ.get(ENV_MODEL, ""),
            api_key=os.environ.get(ENV_API_KEY) or None,
            timeout=float(os.environ.get(ENV_TIMEOUT, "30")),
            temperature=float(os.environ.get(ENV_TEMPERATURE, "0")),
        )

    @classmethod
    def from_values(
        cls,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 30.0,
        temperature: float = 0.0,
    ) -> "ProviderConfig":
        return cls(base_url.rstrip("/"), model, api_key, timeout, temperature)

    def check_real_call(self) -> None:
        missing = [
            name
            for name, value in (
                (ENV_BASE_URL, self.base_url),
                (ENV_MODEL, self.model),
                (ENV_API_KEY, self.api_key),
            )
            if not value
        ]
        if missing:
            raise errors.AIError(
                code=errors.NO_CREDENTIAL,
                message="未配置真实模型调用所需的环境变量：" + ", ".join(missing),
                detail={"missing": missing},
                retryable=False,
            )


@dataclass
class ModelResponse:
    content: str
    request_id: str
    model: str
    source: str  # qwen | mock
    raw_snippet: str  # 已脱敏
    usage: dict[str, Any] | None = None
    latency_ms: float = 0.0


class QwenProvider:
    """真实调用与离线 Mock 共用接口；Mock 结果必须显式标注 source='mock'。"""

    def __init__(self, config: ProviderConfig | None = None) -> None:
        self.config = config or ProviderConfig.from_env()
        self._client = httpx.Client(timeout=httpx.Timeout(self.config.timeout))

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        source: str = "qwen",
        response_format: dict[str, Any] | None = None,
        request_id: str | None = None,
        mock_fn: Callable[[list[dict[str, str]]], str] | None = None,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        rid = request_id or new_request_id()
        if source == "mock":
            return self._mock_chat(messages, rid, mock_fn)
        if source != "qwen":
            raise errors.AIError(
                code=errors.NO_CREDENTIAL,
                message="source 只能是 qwen 或 mock",
                detail={"source": source},
                retryable=False,
            )

        self.config.check_real_call()
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "response_format": response_format or {"type": "json_object"},
        }
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        payload, message, latency_ms = self._completion(body, timeout=timeout)
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise errors.AIError(errors.EMPTY_RESPONSE, "模型响应正文为空")

        return ModelResponse(
            content=content.strip(),
            request_id=rid,
            model=self.config.model,
            source="qwen",
            raw_snippet=self._safe_snippet(json.dumps(payload, ensure_ascii=False)),
            usage=payload.get("usage"),
            latency_ms=latency_ms,
        )

    def chat_tools(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]],
        evidence_ids: frozenset[str] = frozenset(),
        request_id: str | None = None,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> AgentModelResponse:
        """发起一次原生工具调用请求，由 Runtime 提供完整消息及本轮证据集合。"""
        validators = tool_validators(tools)
        self.config.check_real_call()
        rid = request_id or new_request_id()
        citation_rule = (
            "本轮允许引用的证据 ID（JSON 数组）为 "
            + json.dumps(sorted(evidence_ids), ensure_ascii=False)
            + "。只在引用这些官方证据时使用 [[ID]]。数组为空时回复中不要出现双中括号。"
            " 模拟审核结果、求解输出及一般知识可以直接叙述，不要为它们生成证据标记。"
        )
        # Keep the trusted reminder before the conversation and preserve existing system instructions.
        if messages and messages[0].get("role") == "system":
            system = {**messages[0], "content": messages[0]["content"] + "\n" + citation_rule}
            wire_messages = [system, *messages[1:]]
        else:
            wire_messages = [{"role": "system", "content": citation_rule}, *messages]
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": wire_messages,
            "temperature": self.config.temperature,
            "enable_thinking": False,
        }
        if tools:
            body.update(tools=tools, tool_choice="auto")
        if max_tokens is not None:
            body['max_tokens'] = max_tokens

        started = perf_counter()
        model = self.config.model
        usage = None
        calls = ()
        error_code = None
        try:
            payload, message, latency_ms = self._completion(body, diagnostics=False, timeout=timeout)
            reported_model = payload.get("model")
            if isinstance(reported_model, str) and reported_model:
                model = reported_model
            raw_usage = payload.get("usage")
            if isinstance(raw_usage, dict):
                usage = {key: raw_usage[key] for key in
                         ("prompt_tokens", "completion_tokens", "total_tokens")
                         if type(raw_usage.get(key)) is int}
            choice = payload["choices"][0]
            content, calls = parse_agent_message(message, choice.get("finish_reason"),
                                                 validators, evidence_ids)
            upstream_id = payload.get("id")
            return AgentModelResponse(
                content=content, tool_calls=calls, request_id=rid, model=model,
                provider_response_id=upstream_id if isinstance(upstream_id, str) else None,
                usage=usage, latency_ms=latency_ms,
            )
        except errors.AIError as exc:
            error_code = exc.code
            exc.detail.update(request_id=rid, latency_ms=round((perf_counter() - started) * 1000, 2),
                              source="qwen", model=model, usage=usage)
            raise
        finally:
            logger.info(
                "qwen.chat_tools request_id=%s calls=1 latency_ms=%.2f usage=%s tools=%s error=%s",
                self._safe_snippet(rid), (perf_counter() - started) * 1000, usage,
                [self._safe_snippet(call.name) for call in calls], error_code,
            )

    def _safe_snippet(self, text: str) -> str:
        if self.config.api_key:
            text = text.replace(self.config.api_key, "***MASKED***")
        return mask_secret(text)[:500]

    def _completion(
        self, body: dict[str, Any], *, diagnostics: bool = True, timeout: float | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], float]:
        headers = {
            "Authorization": "Bearer " + str(self.config.api_key),
            "Content-Type": "application/json",
        }
        url = self.config.base_url + "/chat/completions"
        started = perf_counter()

        try:
            options = {"timeout": min(timeout, self.config.timeout)} if timeout is not None else {}
            resp = self._client.post(url, json=body, headers=headers, **options)
        except httpx.TimeoutException as exc:
            raise errors.AIError(
                code=errors.REQUEST_TIMEOUT,
                message=f"模型请求超时（{self.config.timeout}s）",
                detail={"timeout": self.config.timeout},
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise errors.AIError(
                code=errors.HTTP_ERROR,
                message="模型服务不可达：" + type(exc).__name__,
                detail={"error": type(exc).__name__},
                retryable=True,
            ) from exc

        latency_ms = (perf_counter() - started) * 1000
        if resp.status_code < 200 or resp.status_code >= 300:
            code = errors.HTTP_ERROR
            if resp.status_code == 400:
                try:
                    if resp.json()["error"]["code"] == "Arrearage":
                        code = errors.ACCOUNT_UNAVAILABLE
                except (ValueError, KeyError, TypeError):
                    pass
            raise errors.AIError(
                code=code,
                message=f"模型服务返回 HTTP {resp.status_code}",
                detail={
                    "status_code": resp.status_code,
                    "body": self._safe_snippet(resp.text) if diagnostics else "",
                    "latency_ms": round(latency_ms, 2),
                },
                retryable=resp.status_code in (408, 429, 500, 502, 503, 504),
            )

        try:
            payload = resp.json()
            message = payload["choices"][0]["message"]
            if not isinstance(message, dict):
                raise TypeError("message must be an object")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise errors.AIError(
                code=errors.INVALID_JSON,
                message="模型响应不是合法的 Chat Completions JSON",
                detail={"snippet": self._safe_snippet(resp.text)} if diagnostics else {},
                retryable=False,
            ) from exc
        return payload, message, round(latency_ms, 2)

    def _mock_chat(
        self,
        messages: list[dict[str, str]],
        rid: str,
        mock_fn: Callable[[list[dict[str, str]]], str] | None,
    ) -> ModelResponse:
        if mock_fn is None:
            raise errors.AIError(
                code=errors.NO_CREDENTIAL,
                message="source='mock' 但未提供 mock_fn",
                detail={},
                retryable=False,
            )
        content = mock_fn(messages)
        if not isinstance(content, str):
            raise errors.AIError(
                code=errors.INVALID_JSON,
                message="mock_fn 必须返回字符串 JSON",
                detail={},
                retryable=False,
            )
        return ModelResponse(
            content=content,
            request_id=rid,
            model="offline-mock-v1",
            source="mock",
            raw_snippet="[OFFLINE MOCK] " + content[:500],
            usage=None,
            latency_ms=0.0,
        )


def write_transcript(
    path: str | Path,
    *,
    request: dict[str, Any],
    response: ModelResponse | None = None,
    error: errors.AIError | None = None,
) -> Path:
    """只记录调用元数据；用户输入、模型正文及错误详情均不落盘。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": response.source if response else "qwen",
        "request_id": response.request_id if response else request.get("request_id", ""),
        "model": response.model if response else None,
        "latency_ms": response.latency_ms if response else None,
        "error_code": error.code if error else None,
    }
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return p


def extract_json_object(text: str) -> str:
    """截取第一个完整 JSON 对象；只截取，不修补语法。"""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    if start < 0:
        raise errors.AIError(errors.INVALID_JSON, "模型输出中找不到 JSON 对象", {})
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[start:i + 1]
    raise errors.AIError(errors.INVALID_JSON, "模型输出 JSON 对象未闭合", {})
