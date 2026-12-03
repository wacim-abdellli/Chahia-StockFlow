"""Bootstrap roles and optional initial admin account via explicit environment variables."""

import os
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.domain.state_machine import RoleName
from app.models.auth import Role, User
from app.services.audit import record_audit_log

ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.WORKER: "Warehouse worker: captures, verifies, and submits Bons into batches",
    RoleName.MANAGER: "Warehouse manager (Chef): reviews batches, approves Sage prep, performs final registration",
    RoleName.ADMIN: "System administrator: manages users and system configuration",
}


def seed_roles(db) -> dict[str, Role]:
    """Ensure the three canonical system roles exist."""
    roles_by_name: dict[str, Role] = {}
    for role_name, description in ROLE_DESCRIPTIONS.items():
        role = db.scalar(select(Role).where(Role.name == role_name.value))
        if role is None:
            role = Role(name=role_name.value, description=description)
            db.add(role)
            db.flush()
        roles_by_name[role_name.value] = role
    return roles_by_name


def main() -> int:
    """Seed base roles and, if SEED_ADMIN_PASSWORD is set, bootstrap an admin user."""
    admin_username = os.environ.get("SEED_ADMIN_USERNAME", "admin")
    admin_full_name = os.environ.get("SEED_ADMIN_FULL_NAME", "Chahia Admin")
    admin_password = os.environ.get("SEED_ADMIN_PASSWORD")

    with SessionLocal() as db:
        roles = seed_roles(db)
        if admin_password:
            existing = db.scalar(select(User).where(User.username == admin_username))
            if existing is None:
                admin = User(
                    username=admin_username,
                    full_name=admin_full_name,
                    password_hash=hash_password(admin_password),
                    role_id=roles[RoleName.ADMIN.value].id,
                    is_active=True,
                )
                db.add(admin)
                db.flush()
                record_audit_log(
                    db,
                    actor_user_id=admin.id,
                    actor_type="system",
                    action="seed.admin_created",
                    entity_type="user",
                    entity_id=str(admin.id),
                    details={"username": admin.username},
                )
                print(f"Created admin user '{admin.username}'.")
            else:
                print(f"Admin user '{admin_username}' already exists.")
        db.commit()
    print("Roles seeded successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
