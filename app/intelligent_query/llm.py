import json
from urllib.request import Request, urlopen

from . import config


class ModelUnavailable(RuntimeError):
    pass


class ModelOutputError(ValueError):
    pass


def chat(messages, schema, timeout):
    """使用 Ollama JSON Schema 结构化输出，模型输出仍须经过业务校验。"""
    payload = {
        "model": config.LLM_MODEL, "messages": messages, "format": schema, "stream": False, "think": False,
        "options": {"num_ctx": config.LLM_CONTEXT, "temperature": 0.1, "num_predict": config.LLM_MAX_OUTPUT_TOKENS},
    }
    request = Request(
        config.OLLAMA_URL.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=min(config.LLM_TIMEOUT, timeout)) as response:
            result = json.load(response)
        if result.get("done_reason") == "length":
            raise ModelOutputError("模型输出不完整")
        return json.loads(result["message"]["content"])
    except TimeoutError as exc:
        raise ModelUnavailable(f"Ollama {config.LLM_MODEL} 调用超时") from exc
    except OSError as exc:
        raise ModelUnavailable(f"Ollama {config.LLM_MODEL} 调用失败：{exc}") from exc
    except ModelOutputError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise ModelOutputError(f"Ollama {config.LLM_MODEL} 输出解析失败：{exc}") from exc
