"""Create or promote a platform superadmin.

Usage (password is read from the environment, never from argv):
    SUPERADMIN_PASSWORD='...' python -m app.scripts.create_superadmin you@example.com "Your Name"
"""

import os
import sys

from sqlalchemy import select

import app.db_models  # noqa: F401
from app.core.db import get_db
from app.core.security import hash_password
from app.iam.models import User


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    email, full_name = sys.argv[1].lower(), sys.argv[2]
    password = os.environ.get("SUPERADMIN_PASSWORD", "")
    db = next(get_db())
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        if len(password) < 12:
            sys.exit("Set SUPERADMIN_PASSWORD (12+ chars) to create a new user.")
        user = User(email=email, password_hash=hash_password(password), full_name=full_name)
        db.add(user)
    user.platform_role = "superadmin"
    db.commit()
    print(f"{email} is now a superadmin")


if __name__ == "__main__":
    main()
