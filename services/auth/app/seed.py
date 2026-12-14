"""Seed admin user. Password comes from ADMIN_PASSWORD env or is randomly generated once."""
import os
import secrets
import string
from pathlib import Path
from app.config import settings
from app.db import SessionLocal
from app.models import User
from app.security import hash_password
from app.roles import SUPER_ADMIN
from app.config import settings


def _random_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def main() -> None:
    if settings.auth_realm not in {"legacy", "admin"}:
        return
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == settings.admin_email.lower()).first()
        if existing:
            return
        password = settings.admin_password or _random_password()
        from datetime import datetime, timezone
        user = User(
            email=settings.admin_email.lower(),
            password_hash=hash_password(password),
            full_name="مدیر فروشگاه",
            role=SUPER_ADMIN,
            email_verified_at=datetime.now(timezone.utc),
        )
        db.add(user)
        db.commit()
        cred_path = Path(settings.admin_credentials_file)
        try:
            cred_path.parent.mkdir(parents=True, exist_ok=True)
            lines = [
                f"email={settings.admin_email.lower()}",
                f"password={password}",
                "note=Generated at first boot. Rotate after first login.",
                "",
            ]
            cred_path.write_text("\n".join(lines))
            os.chmod(cred_path, 0o600)
        except OSError:
            pass
    finally:
        db.close()


if __name__ == "__main__":
    main()
