"""Enroll the VOID Control administrator without passing secrets on command lines."""

import base64
import getpass
import hashlib
import hmac
import re
import secrets
import struct
import subprocess
import tempfile
import time

from argon2 import PasswordHasher

BACKEND_PROJECT = "prj_x2ZNJtJgh12tkBNechlzdCnyaqYq"


def authenticator_code(key: bytes, step: int) -> str:
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7fffffff) % 1000000:06d}"


def main() -> None:
    print("Enroll or replace the administrator for production VOID Control.")
    email = input("Administrator email: ").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit("Enter a valid email address.")
    password = getpass.getpass("New administrator password (at least 16 characters): ")
    if not 16 <= len(password) <= 256 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("The passwords must match and have 16–256 characters.")
    key = secrets.token_bytes(20)
    totp_secret = base64.b32encode(key).decode()
    print("\nIn your authenticator app, add a time-based account named VOID Control.")
    print(f"Enter this setup key in the authenticator app: {totp_secret}")
    code = getpass.getpass("Enter the six-digit code shown by your authenticator: ").strip()
    step = int(time.time()) // 30
    if not any(hmac.compare_digest(code, authenticator_code(key, candidate)) for candidate in (step - 1, step, step + 1)):
        raise SystemExit("The authenticator code could not be verified. No Vercel settings were changed.")
    if input("Apply the new administrator credentials to production? Type YES: ") != "YES":
        raise SystemExit("No Vercel settings were changed.")
    values = {
        "CONTROL_ADMIN_PASSWORD_HASH": PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4).hash(password),
        "CONTROL_ADMIN_TOTP_SECRET": totp_secret,
        "CONTROL_ADMIN_EMAIL": email,
    }
    with tempfile.TemporaryDirectory() as directory:
        for name, value in values.items():
            result = subprocess.run(
                ["vercel", "--cwd", directory, "env", "add", name, "--project", BACKEND_PROJECT,
                 "--environment", "production", "--sensitive", "--yes", "--force"],
                input=value, text=True, capture_output=True,
            )
            if result.returncode:
                raise SystemExit(f"Vercel could not save {name}. Check your Vercel CLI session and run enrollment again.")
    print("Administrator settings saved. Redeploy void-omega-nine.vercel.app to activate them.")


if __name__ == "__main__":
    main()
