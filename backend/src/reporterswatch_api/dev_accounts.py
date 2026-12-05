"""Create disabled example identities, never passwords, MFA secrets or sessions."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .database import create_database
from .models import Role, User


def seed_accounts(settings: Settings, session: Session) -> int:
    if settings.env != "dev" or not settings.enable_dev_accounts:
        raise ValueError("set RW_ENV=dev and RW_ENABLE_DEV_ACCOUNTS=true explicitly")
    added = 0
    for role in Role:
        login = f"demo-{role.value.lower()}"
        if session.scalar(select(User).where(User.login == login)) is None:
            session.add(User(login=login, role=role, active=False, mfa_enabled=False))
            added += 1
    session.commit()
    return added


if __name__ == "__main__":
    config = Settings()
    engine = create_database(config)
    try:
        with Session(engine) as session:
            print(f"Disabled example identities created: {seed_accounts(config, session)}")
    finally:
        engine.dispose()
