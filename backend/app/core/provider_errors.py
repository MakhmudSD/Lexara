"""Safe provider failures: never expose upstream response bodies or credentials."""
from openai import APIError, APIStatusError, APITimeoutError, RateLimitError

from app.core.exceptions import AppError

PROVIDER_AUTH_CODE = "provider_unavailable"
PROVIDER_AUTH_MESSAGE = "The AI service is temporarily unavailable. Please try again later or contact support."


def provider_auth_failure(exc: Exception) -> bool:
    return (
        isinstance(exc, AppError) and exc.code == PROVIDER_AUTH_CODE
        or isinstance(exc, APIStatusError) and exc.status_code in (401, 403)
    )


def provider_auth_error() -> AppError:
    return AppError(503, PROVIDER_AUTH_CODE, PROVIDER_AUTH_MESSAGE)


def map_provider_error(exc: Exception) -> AppError:
    if provider_auth_failure(exc):
        return provider_auth_error()
    if isinstance(exc, AppError):
        return exc
    if isinstance(exc, RateLimitError):
        return AppError(429, "rate_limited", "The AI service is busy. Please try again later.")
    if isinstance(exc, APITimeoutError):
        return AppError(504, "llm_timeout", "The AI service timed out. Please try again.")
    if isinstance(exc, APIError):
        return AppError(502, "llm_error", "The AI service could not complete the request. Please try again.")
    return AppError(502, "llm_error", "The AI service could not complete the request. Please try again.")
