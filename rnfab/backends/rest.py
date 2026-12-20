"""JSON over HTTP for the backend modules, with errors that name the service and the step."""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from rnfab.redact import Redactor

# A setup step makes one small request. A backend that takes longer is treated as down.
TIMEOUT_SECONDS = 20
# Enough of an error body to show the service's reason without flooding the terminal.
MAX_ERROR_TEXT = 300
USER_AGENT = "rnfab"


class RestError(Exception):
    """A request failed. The text names the service and the step, and never holds the API key."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class RestClient:
    def __init__(self, service, base_url, api_key):
        self.service = service
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def request(self, step, method, path, body=None, query=None):
        url = f"{self.base_url}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        # An invalid URL raises errors whose text quotes the URL, so only what went wrong is reported.
        try:
            request = urllib.request.Request(
                url,
                data=None if body is None else json.dumps(body).encode(),
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": USER_AGENT,
                },
                method=method,
            )
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            try:
                text = error.read().decode(errors="replace")
            except (OSError, http.client.HTTPException):
                text = ""
            # A service might echo the key back. Hide it before the text is cut, so no part of it survives.
            reason = Redactor([self.api_key])(text).strip()[:MAX_ERROR_TEXT]
            message = f"{self.service}: {step}: HTTP {error.code}{': ' + reason if reason else ''}"
            raise RestError(message, error.code) from None
        except (urllib.error.URLError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise RestError(f"{self.service}: {step}: can't connect ({type(reason).__name__})") from None
        except http.client.IncompleteRead:
            raise RestError(f"{self.service}: {step}: the answer was cut off") from None
        except (ValueError, http.client.HTTPException):
            raise RestError(f"{self.service}: {step}: the URL isn't a valid http:// or https:// address") from None
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            raise RestError(f"{self.service}: {step}: the response isn't JSON") from None
