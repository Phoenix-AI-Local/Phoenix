"""Security middleware tests for Phoenix localhost guard (DNS rebinding, CSRF, headers)."""
import unittest


class TestSecurityMiddleware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as phoenix_app
        phoenix_app.app.config["TESTING"] = True
        cls.client = phoenix_app.app.test_client()

    def test_security_headers_present(self):
        res = self.client.get("/api/llm/status")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(res.headers.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(res.headers.get("Cross-Origin-Resource-Policy"), "same-origin")

    def test_blocks_dns_rebinding_host(self):
        res = self.client.get("/api/llm/status", headers={"Host": "evil.example.com:5000"})
        self.assertEqual(res.status_code, 403)

    def test_blocks_cross_site_post(self):
        res = self.client.post(
            "/api/chat/append",
            json={"role": "user", "content": "csrf"},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(res.status_code, 403)

    def test_blocks_untrusted_origin_post(self):
        res = self.client.post(
            "/api/chat/append",
            json={"role": "user", "content": "csrf"},
            headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(res.status_code, 403)

    def test_blocks_null_origin_on_clear(self):
        res = self.client.get("/clear", headers={"Origin": "null"})
        self.assertEqual(res.status_code, 403)

    def test_allows_local_origin(self):
        res = self.client.get(
            "/api/llm/status",
            headers={"Host": "127.0.0.1:5000", "Origin": "http://127.0.0.1:5000"},
        )
        self.assertEqual(res.status_code, 200)


if __name__ == "__main__":
    unittest.main()
