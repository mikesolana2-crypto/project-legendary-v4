import asyncio
from types import SimpleNamespace

from starlette.responses import Response

from app.main import security_headers


def _request(path):
    return SimpleNamespace(url=SimpleNamespace(path=path))


def test_security_headers_are_added_to_api_responses():
    async def run():
        async def next_response(_request):
            return Response("ok", status_code=200)

        response = await security_headers(_request("/api/health"), next_response)
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert response.headers["Cache-Control"] == "no-store"
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert "object-src 'none'" in response.headers["Content-Security-Policy"]
        assert "frame-src 'none'" in response.headers["Content-Security-Policy"]
        assert "camera=()" in response.headers["Permissions-Policy"]

    asyncio.run(run())


def test_security_headers_are_added_to_error_responses_too():
    async def run():
        async def next_response(_request):
            return Response("unavailable", status_code=503)

        response = await security_headers(_request("/"), next_response)
        assert response.status_code == 503
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Cache-Control"] == "no-store"

    asyncio.run(run())


def test_unhandled_exceptions_return_generic_500_with_security_headers():
    async def run():
        async def explode(_request):
            raise RuntimeError("private internal detail")

        response = await security_headers(_request("/api/private"), explode)
        assert response.status_code == 500
        assert response.body == b'{"detail":"Internal server error"}'
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Cache-Control"] == "no-store"
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert b"private internal detail" not in response.body

    asyncio.run(run())
