"""Create a verified local publisher and two disposable demonstration workspaces."""

import asyncio
import os

from sqlalchemy.engine import make_url

from src.core.config import settings
from src.core.database import async_session_maker, engine
from src.core.security import hash_password
from src.models.user import AuthIdentity, User
from src.models.workspace import WorkspaceMembership
from src.services.auth_service import AuthService
from src.services.workspace_service import WorkspaceService

EMAIL = "canvas-owner@example.com"
PASSWORD = "void-local-canvas"


async def seed() -> None:
    url = make_url(settings.DATABASE_URL)
    if url.host != "127.0.0.1" or url.database != "void_canvas_demo" or url.query:
        raise SystemExit("The Canvas demo requires its isolated local database.")
    if os.environ.get("ENVIRONMENT") != "development":
        raise SystemExit("The Canvas demo requires the development environment.")

    engine.echo = False

    async with async_session_maker() as db:
        user = User(email=EMAIL, display_name="Canvas owner", is_email_verified=True)
        db.add(user)
        await db.flush()
        db.add(AuthIdentity(
            user_id=user.id, provider="email_password", provider_user_id=EMAIL,
            password_hash=hash_password(PASSWORD),
        ))
        workspaces = WorkspaceService(db)
        first = await workspaces.create_workspace(user.id, "Canvas Lab A", "canvas-lab-a")
        second = await workspaces.create_workspace(user.id, "Canvas Lab B", "canvas-lab-b")
        publisher_email = EMAIL
        if settings.marketplace_available:
            publisher_email = "marketplace-publisher@example.com"
            publisher = User(email=publisher_email, display_name="Marketplace publisher", is_email_verified=True)
            db.add(publisher)
            await db.flush()
            db.add_all([
                AuthIdentity(user_id=publisher.id, provider="email_password", provider_user_id=publisher_email,
                             password_hash=hash_password(PASSWORD)),
                WorkspaceMembership(workspace_id=first.id, user_id=publisher.id, role="member"),
            ])
        await db.flush()
        session = await AuthService(db).authenticate_user(publisher_email, PASSWORD)
        await db.commit()
        print(first.id, second.id, session.access_token)


if __name__ == "__main__":
    asyncio.run(seed())
