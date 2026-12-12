"""Enroll the VOID Control administrator without passing secrets on command lines."""

import getpass
import re
import subprocess
import tempfile

from argon2 import PasswordHasher

BACKEND_PROJECT = "prj_x2ZNJtJgh12tkBNechlzdCnyaqYq"


def main() -> None:
    print("Enroll or replace the administrator for production VOID Control.")
    email = input("Administrator email: ").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit("Enter a valid email address.")
    password = getpass.getpass("New administrator password (at least 16 characters): ")
    if not 16 <= len(password) <= 256 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("The passwords must match and have 16–256 characters.")
    if input("Apply the new administrator credentials to production? Type YES: ") != "YES":
        raise SystemExit("No Vercel settings were changed.")
    values = {
        "CONTROL_ADMIN_PASSWORD_HASH": PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4).hash(password),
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
