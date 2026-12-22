"""OpenAI-compatible clients: make provider auth status terminal, not retryable."""
import httpx
import openai


def _stop_auth_retry(response: httpx.Response) -> None:
    # The SDK honors this response hint before checking status. A compatible
    # provider must never be allowed to turn 401/403 into repeat requests.
    if response.status_code in (401, 403):
        response.headers["x-should-retry"] = "false"


async def _stop_auth_retry_async(response: httpx.Response) -> None:
    _stop_auth_retry(response)


def provider_client(api_key: str, *, transport: httpx.BaseTransport | None = None) -> openai.OpenAI:
    return openai.OpenAI(
        api_key=api_key,
        http_client=openai.DefaultHttpxClient(
            event_hooks={"response": [_stop_auth_retry]}, transport=transport,
        ),
    )


def async_provider_client(
    api_key: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: httpx.Timeout | None = None,
) -> openai.AsyncOpenAI:
    # Retain the SDK default retry, timeout, limits and redirect settings.
    client_options = {"timeout": timeout} if timeout is not None else {}
    return openai.AsyncOpenAI(
        api_key=api_key,
        http_client=openai.DefaultAsyncHttpxClient(
            event_hooks={"response": [_stop_auth_retry_async]}, transport=transport,
            **client_options,
        ),
        **client_options,
    )
