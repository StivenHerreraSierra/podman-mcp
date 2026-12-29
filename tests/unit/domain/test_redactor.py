from __future__ import annotations

from podman_mcp.domain.services.redactor import REDACTED, SecretRedactor


class TestSecretRedactor:
    def test_redacts_sensitive_mapping_keys_and_preserves_safe_values(self) -> None:
        redactor = SecretRedactor()
        result = redactor.redact_mapping(
            {
                "APP_ENV": "dev",
                "POSTGRES_PASSWORD": "super-secret-password",
                "API_KEY": "plain-api-key",
                "AUTH_TOKEN": "tok-123",
                "DATABASE_URL": "postgresql://admin:hunter2@db:5432/app",
                "CLIENT_SECRET": "xyz",
                "SAFE_URL": "https://user:mypass@example.com/api",
            }
        )
        assert result["APP_ENV"] == "dev"
        assert result["POSTGRES_PASSWORD"] == REDACTED
        assert result["API_KEY"] == REDACTED
        assert result["AUTH_TOKEN"] == REDACTED
        assert result["DATABASE_URL"] == REDACTED
        assert result["CLIENT_SECRET"] == REDACTED
        assert "mypass" not in result["SAFE_URL"]
        assert REDACTED in result["SAFE_URL"]

    def test_redacts_url_credentials_and_auth_headers_in_text(self) -> None:
        redactor = SecretRedactor()
        text = (
            "Connecting to postgres://alice:s3cr3t@localhost:5432/db\n"
            "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjMifQ.sig123\n"
            "Authorization: Basic dXNlcjpwYXNz\n"
        )
        cleaned = redactor.redact_text(text)
        assert "s3cr3t" not in cleaned
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in cleaned
        assert "dXNlcjpwYXNz" not in cleaned
        assert REDACTED in cleaned

    def test_redacts_provider_tokens_inline_secrets_and_pem_keys(self) -> None:
        redactor = SecretRedactor()
        text = (
            "ghp_abcdefghijklmnopqrstuvwxyz123456\n"
            "github_pat_11ABCDEFGH_0123456789abcdef\n"
            "sk-live-1234567890abcdef123456\n"
            "AKIAIOSFODNN7EXAMPLE\n"
            "xoxb-1234567890-abcdef\n"
            "glpat-abcdef1234567890\n"
            "password=topsecret\n"
            '{"api_key": "my-json-secret"}\n'
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
        )
        cleaned = redactor.redact_text(text)
        for leaked in (
            "ghp_abcdefghijklmnopqrstuvwxyz123456",
            "github_pat_11ABCDEFGH_0123456789abcdef",
            "sk-live-1234567890abcdef123456",
            "AKIAIOSFODNN7EXAMPLE",
            "xoxb-1234567890-abcdef",
            "glpat-abcdef1234567890",
            "topsecret",
            "my-json-secret",
            "MIIEpAIBAAKCAQEA",
        ):
            assert leaked not in cleaned

    def test_redacts_command_arguments(self) -> None:
        redactor = SecretRedactor()
        args = redactor.redact_command(
            ["curl", "-H", "Authorization: Bearer secret123", "https://u:p@example.com"]
        )
        assert args[0] == "curl"
        assert "secret123" not in args[2]
        assert ":p@" not in args[3]

    def test_sanitizes_host_filesystem_paths(self) -> None:
        redactor = SecretRedactor()
        raw = (
            "Failed reading /home/alice/.local/share/containers/storage "
            "and /run/user/1000/podman/podman.sock and /var/lib/containers/x and /tmp/build123"
        )
        sanitized = redactor.sanitize_host_paths(raw)
        assert "/home/alice" not in sanitized
        assert "/run/user/1000" not in sanitized
        assert "/var/lib/containers" not in sanitized
        assert "/tmp/build123" not in sanitized
