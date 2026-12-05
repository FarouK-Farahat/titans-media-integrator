"""Turn any network/API problem into one friendly error the UI can show."""
import httpx


class PlatformError(Exception):
    """Something went wrong talking to a platform. `message` is shown to the user."""

    def __init__(self, platform: str, message: str, auth_expired: bool = False):
        super().__init__(f"{platform}: {message}")
        self.platform = platform
        self.message = message
        self.auth_expired = auth_expired   # True -> user must log in again


def explain(platform: str, exc: Exception) -> PlatformError:
    """Map low-level exceptions to messages a user understands."""
    if isinstance(exc, PlatformError):
        return exc
    if isinstance(exc, httpx.TimeoutException):
        return PlatformError(platform, "The server took too long to answer. Try again.")
    if isinstance(exc, httpx.ConnectError):
        return PlatformError(platform, "Can't reach the server. Check your internet connection.")
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return PlatformError(platform, "Login expired or was refused. Please log in again.", auth_expired=True)
        if code == 404:
            return PlatformError(platform, "Not found (the post or account may have been deleted).")
        if code == 429:
            return PlatformError(platform, "Too many requests. Wait a minute, then refresh.")
        if code >= 500:
            return PlatformError(platform, f"The platform is having problems right now (HTTP {code}).")
        return PlatformError(platform, f"Request failed (HTTP {code}).")
    if isinstance(exc, httpx.HTTPError):
        return PlatformError(platform, "Network error. Check your connection.")
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return PlatformError(platform, "Got an unexpected answer from the platform.")
    return PlatformError(platform, f"Unexpected error: {exc}")
