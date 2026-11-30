
"""Pass raw HTTP bytes through the real handler without requiring a TCP client."""
from http.client import HTTPResponse
from http.cookies import SimpleCookie
from io import BytesIO

from server import Handler


class ByteStream:
    def __init__(self, incoming):
        self.incoming = incoming
        self.outgoing = BytesIO()

    def makefile(self, mode, *args):
        return BytesIO(self.incoming)

    def sendall(self, data):
        self.outgoing.write(data)


class LocalHTTP:
    def __init__(self, server):
        self.server = server
        self.cookie = ""

    def send(self, method, path, body=b"", headers=None):
        fields = {"Host":"localhost", "Content-Length":str(len(body))}
        if self.cookie:
            fields["Cookie"] = self.cookie
        fields.update(headers or {})
        head = [f"{method} {path} HTTP/1.1", *(f"{k}: {v}" for k,v in fields.items()), "", ""]
        stream = ByteStream("\r\n".join(head).encode("latin1") + body)
        Handler(stream, ("127.0.0.1", 0), self.server)
        with HTTPResponse(ByteStream(stream.outgoing.getvalue())) as response:
            response.begin()
            if response.getheader("Set-Cookie"):
                cookie = SimpleCookie(response.getheader("Set-Cookie"))
                self.cookie = "ft_session=" + cookie["ft_session"].value
            return response.status, dict(response.getheaders()), response.read()
