import json
import urllib.parse
from typing import Any, Dict, List, Optional
from backend.tests.async_helper import run_sync


class AsgiResponse:
    def __init__(self, status_code: int, headers: List[tuple], body: bytes):
        self.status_code = status_code
        self.headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in headers}
        self._body = body

    @property
    def content(self) -> bytes:
        return self._body

    @property
    def text(self) -> str:
        return self._body.decode("utf-8")

    def json(self) -> Any:
        return json.loads(self.text)


class DirectAsgiClient:
    """Direct synchronous ASGI test client that bypasses anyio/socketpair thread requirements."""

    def __init__(self, app):
        self.app = app

    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json_data: Any = None,
        files: Optional[Dict[str, Any]] = None,
    ) -> AsgiResponse:
        parsed_url = urllib.parse.urlparse(url)
        path = parsed_url.path
        query_string = parsed_url.query.encode("ascii")

        raw_headers = []
        body_bytes = b""

        if json_data is not None:
            body_bytes = json.dumps(json_data).encode("utf-8")
            raw_headers.append((b"content-type", b"application/json"))
        elif files is not None:
            boundary = "----WebKitFormBoundaryDirectTestClient"
            raw_headers.append((b"content-type", f"multipart/form-data; boundary={boundary}".encode("ascii")))
            parts = []
            for field_name, file_info in files.items():
                filename, file_content, mime = file_info
                if hasattr(file_content, "read"):
                    data = file_content.read()
                elif isinstance(file_content, str):
                    data = file_content.encode("utf-8")
                else:
                    data = file_content
                part = (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                    f"Content-Type: {mime}\r\n\r\n"
                ).encode("utf-8") + data + b"\r\n"
                parts.append(part)
            parts.append(f"--{boundary}--\r\n".encode("utf-8"))
            body_bytes = b"".join(parts)

        if headers:
            for k, v in headers.items():
                raw_headers.append((k.lower().encode("latin-1"), str(v).encode("latin-1")))

        raw_headers.append((b"content-length", str(len(body_bytes)).encode("ascii")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string,
            "headers": raw_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 80),
        }

        request_sent = False
        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": body_bytes, "more_body": False}
            return {"type": "http.request", "body": b"", "more_body": False}

        status_code = 200
        response_headers = []
        response_body = []

        async def send(message):
            nonlocal status_code, response_headers, response_body
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_headers = message.get("headers", [])
            elif message["type"] == "http.response.body":
                response_body.append(message.get("body", b""))

        run_sync(self.app(scope, receive, send))
        return AsgiResponse(status_code, response_headers, b"".join(response_body))

    def get(self, url: str, headers: Optional[Dict[str, str]] = None) -> AsgiResponse:
        return self.request("GET", url, headers=headers)

    def post(
        self,
        url: str,
        json: Any = None,
        files: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> AsgiResponse:
        return self.request("POST", url, headers=headers, json_data=json, files=files)

    def patch(
        self,
        url: str,
        json: Any = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> AsgiResponse:
        return self.request("PATCH", url, headers=headers, json_data=json)

    def put(
        self,
        url: str,
        json: Any = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> AsgiResponse:
        return self.request("PUT", url, headers=headers, json_data=json)

    def delete(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> AsgiResponse:
        return self.request("DELETE", url, headers=headers)
