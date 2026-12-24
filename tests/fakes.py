"""Stand-ins for the AC Infinity cloud."""

import json
from typing import Any

import requests


def reply(
    data: Any = None, code: int = 200, status: int = 200, msg: str = ""
) -> requests.Response:
    """Build a real Response carrying the API's {code, msg, data} envelope."""
    return raw_reply(json.dumps({"code": code, "msg": msg, "data": data}), status)


def raw_reply(body: str, status: int = 200) -> requests.Response:
    """Build a real Response with any body, including one that is not JSON."""
    response = requests.Response()
    response.status_code = status
    response.raw = None
    response._content = body.encode()  # pylint: disable=protected-access
    return response


class FakeSession:
    """Answers POSTs per endpoint and records them.

    The last reply for an endpoint repeats, so a client that loops is caught by
    the call limit instead of running out of replies.
    """

    def __init__(self, **replies: Any) -> None:
        self.replies = {
            name: list(value) if isinstance(value, (list, tuple)) else [value]
            for name, value in replies.items()
        }
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def post(self, url: str, **kwargs: Any) -> requests.Response:
        """Record the call and return (or raise) the next reply."""
        name = url.split("?", maxsplit=1)[0].rsplit("/", maxsplit=1)[-1]
        self.calls.append((name, url, kwargs))
        assert len(self.calls) <= 20, "the client is looping"
        assert name in self.replies, f"unexpected call to {url}"
        queue = self.replies[name]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def named(self, name: str) -> list[tuple[str, str, dict[str, Any]]]:
        """Return the recorded calls to one endpoint."""
        return [call for call in self.calls if call[0] == name]
