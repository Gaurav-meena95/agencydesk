from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.identity import (
    Agency,
    Client,
    Membership,
    MembershipRole,
    User,
)
from app.models.work import (
    Comment,
    Project,
    ProjectMember,
    Task,
    TaskPriority,
    TaskStatus,
    TimeEntry,
    VisibilityLevel,
)


# Get an existing row by filter or insert a new one (makes seeding idempotent).
def _get_or_create(db: Session, model, defaults: dict | None = None, **filters):
    instance = db.scalar(select(model).filter_by(**filters))
    if instance is not None:
        return instance, False
    params = {**filters, **(defaults or {})}
    instance = model(**params)
    db.add(instance)
    db.flush()
    return instance, True


def run_seed() -> None:
    db = SessionLocal()
    try:
        # 1. Agencies
        alpha, _ = _get_or_create(
            db, Agency, slug="alpha", defaults={"name": "Alpha Studio"}
        )
        beta, _ = _get_or_create(
            db, Agency, slug="beta", defaults={"name": "Beta Labs"}
        )

        # 2. Users (sync demo password so re-seeding always restores known credentials)
        pw = hash_password("password123")
        alpha_admin, _ = _get_or_create(
            db,
            User,
            email="admin@alpha.com",
            defaults={"password_hash": pw, "full_name": "Aarav Admin"},
        )
        alpha_member, _ = _get_or_create(
            db,
            User,
            email="member@alpha.com",
            defaults={"password_hash": pw, "full_name": "Meera Member"},
        )
        acme_client_user, _ = _get_or_create(
            db,
            User,
            email="client@acme.com",
            defaults={"password_hash": pw, "full_name": "Neha Client"},
        )
        # Same email across two agencies with different roles (FS-EC-3).
        multi_user, _ = _get_or_create(
            db,
            User,
            email="multi@agencydesk.dev",
            defaults={"password_hash": pw, "full_name": "Kabir Multi"},
        )
        beta_admin, _ = _get_or_create(
            db,
            User,
            email="admin@beta.com",
            defaults={"password_hash": pw, "full_name": "Vikram Beta"},
        )
        for demo_user in (
            alpha_admin,
            alpha_member,
            acme_client_user,
            multi_user,
            beta_admin,
        ):
            demo_user.password_hash = pw

        # 3. Clients
        acme, _ = _get_or_create(
            db, Client, agency_id=alpha.id, name="Acme Corp"
        )
        globex, _ = _get_or_create(
            db, Client, agency_id=alpha.id, name="Globex Inc"
        )
        wayne, _ = _get_or_create(
            db, Client, agency_id=beta.id, name="Wayne Enterprises"
        )

        # 4. Memberships
        _get_or_create(
            db,
            Membership,
            user_id=alpha_admin.id,
            agency_id=alpha.id,
            defaults={"role": MembershipRole.AGENCY_ADMIN},
        )
        _get_or_create(
            db,
            Membership,
            user_id=alpha_member.id,
            agency_id=alpha.id,
            defaults={"role": MembershipRole.AGENCY_MEMBER},
        )
        _get_or_create(
            db,
            Membership,
            user_id=acme_client_user.id,
            agency_id=alpha.id,
            defaults={"role": MembershipRole.CLIENT_USER, "client_id": acme.id},
        )
        _get_or_create(
            db,
            Membership,
            user_id=multi_user.id,
            agency_id=alpha.id,
            defaults={"role": MembershipRole.CLIENT_USER, "client_id": acme.id},
        )
        _get_or_create(
            db,
            Membership,
            user_id=multi_user.id,
            agency_id=beta.id,
            defaults={"role": MembershipRole.AGENCY_MEMBER},
        )
        _get_or_create(
            db,
            Membership,
            user_id=beta_admin.id,
            agency_id=beta.id,
            defaults={"role": MembershipRole.AGENCY_ADMIN},
        )

        # 5. Projects
        proj_acme, _ = _get_or_create(
            db,
            Project,
            agency_id=alpha.id,
            client_id=acme.id,
            name="Acme Website Redesign",
            defaults={"description": "Marketing site overhaul"},
        )
        proj_globex, _ = _get_or_create(
            db,
            Project,
            agency_id=alpha.id,
            client_id=globex.id,
            name="Globex Mobile App",
            defaults={"description": "Internal iOS prototype"},
        )
        proj_wayne, _ = _get_or_create(
            db,
            Project,
            agency_id=beta.id,
            client_id=wayne.id,
            name="Wayne Security Portal",
            defaults={"description": "Zero-trust dashboard"},
        )

        # Assign alpha_member only to proj_acme (not proj_globex).
        _get_or_create(
            db,
            ProjectMember,
            agency_id=alpha.id,
            project_id=proj_acme.id,
            user_id=alpha_member.id,
        )

        # 6. Tasks (mixed internal & client_visible)
        t_public, created = _get_or_create(
            db,
            Task,
            agency_id=alpha.id,
            project_id=proj_acme.id,
            title="Design Homepage Hero",
            defaults={
                "description": "Create 2 hero banner concepts for client review",
                "status": TaskStatus.IN_REVIEW,
                "priority": TaskPriority.HIGH,
                "visibility": VisibilityLevel.CLIENT_VISIBLE,
                "assignee_id": alpha_member.id,
                "due_date": date.today() + timedelta(days=3),
            },
        )
        if created:
            db.add(
                Comment(
                    agency_id=alpha.id,
                    task_id=t_public.id,
                    author_id=alpha_member.id,
                    body="Uploaded hero banner v1 for your feedback.",
                    visibility=VisibilityLevel.CLIENT_VISIBLE,
                )
            )
            db.add(
                Comment(
                    agency_id=alpha.id,
                    task_id=t_public.id,
                    author_id=alpha_admin.id,
                    body="Internal note: keep budget under 10 hours.",
                    visibility=VisibilityLevel.INTERNAL,
                )
            )
            db.add(
                TimeEntry(
                    agency_id=alpha.id,
                    task_id=t_public.id,
                    user_id=alpha_member.id,
                    duration_minutes=90,
                    note="Hero layout iterations",
                    logged_date=date.today(),
                )
            )

        t_internal, created = _get_or_create(
            db,
            Task,
            agency_id=alpha.id,
            project_id=proj_acme.id,
            title="Internal Margin Audit",
            defaults={
                "description": "Secret internal pricing review",
                "status": TaskStatus.TODO,
                "priority": TaskPriority.LOW,
                "visibility": VisibilityLevel.INTERNAL,
                "assignee_id": alpha_member.id,
            },
        )
        if created:
            db.add(
                TimeEntry(
                    agency_id=alpha.id,
                    task_id=t_internal.id,
                    user_id=alpha_admin.id,
                    duration_minutes=60,
                    note="Internal margin spreadsheet",
                    logged_date=date.today(),
                )
            )

        _get_or_create(
            db,
            Task,
            agency_id=beta.id,
            project_id=proj_wayne.id,
            title="Audit Firewall Rules",
            defaults={
                "description": "Beta Labs confidential task",
                "status": TaskStatus.IN_PROGRESS,
                "priority": TaskPriority.HIGH,
                "visibility": VisibilityLevel.CLIENT_VISIBLE,
            },
        )

        db.commit()
        from app.services.ingestion_service import index_all_existing

        chunk_count = index_all_existing(db)
        user_count = db.scalar(select(func.count(User.id)))
        print(f"Seed complete! Total users in DB: {user_count}, indexed chunks: {chunk_count}")
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
