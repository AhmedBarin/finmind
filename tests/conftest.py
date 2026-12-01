"""Test-wide settings, applied before ``app.core.config.settings`` is built."""

import os

# A throwaway signing key so auth helpers work in tests.
os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-not-for-production-use")
# Most API tests identify the caller with the legacy dev header.
os.environ.setdefault("ALLOW_X_USER_ID_HEADER", "true")
