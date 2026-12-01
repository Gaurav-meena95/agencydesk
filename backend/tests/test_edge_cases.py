from datetime import date
import io

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.identity import (
    Agency,
    Client,
    Invite,
    Membership,
    MembershipRole,
    User,
)
from app.models.work import (
    Comment,
    Project,
    ProjectMember,
    Task,
    TaskStatus,
    TimeEntry,
    VisibilityLevel,
)


def _login(
    client: TestClient,
    portal: str,
    email: str,
    password: str,
    agency_slug: str | None = None,
) -> dict:
    payload = {"email": email, "password": password}
    if agency_slug:
        payload["agency_slug"] = agency_slug
    resp = client.post(f"/api/v1/auth/{portal}/login", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# FS-EC-1: Tenant A cannot read or write Tenant B's data, even by guessing an ID.
def test_fs_ec_1_cross_tenant_isolation(client: TestClient, db: Session) -> None:
    a1 = Agency(name="Alpha", slug="alpha")
    a2 = Agency(name="Beta", slug="beta")
    db.add_all([a1, a2])
    db.flush()

    c1 = Client(agency_id=a1.id, name="Alpha Client")
    c2 = Client(agency_id=a2.id, name="Beta Client")
    db.add_all([c1, c2])
    db.flush()

    p2 = Project(agency_id=a2.id, client_id=c2.id, name="Beta Secret Project")
    db.add(p2)
    db.flush()

    t2 = Task(
        agency_id=a2.id,
        project_id=p2.id,
        title="Beta Secret Task",
        visibility=VisibilityLevel.CLIENT_VISIBLE,
    )
    db.add(t2)

    u1 = User(
        email="admin@alpha.com",
        password_hash=hash_password("pass123"),
        full_name="Alpha Admin",
    )
    db.add(u1)
    db.flush()
    db.add(
        Membership(
            user_id=u1.id, agency_id=a1.id, role=MembershipRole.AGENCY_ADMIN
        )
    )
    db.commit()

    token_a = _login(client, "staff", "admin@alpha.com", "pass123", "alpha")[
        "access_token"
    ]

    # Reading Tenant B's project or task returns 404 (indistinguishable from missing).
    assert (
        client.get(
            f"/api/v1/projects/{p2.id}", headers=_auth_header(token_a)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/tasks/{t2.id}", headers=_auth_header(token_a)
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/tasks/{t2.id}",
            json={"status": "done"},
            headers=_auth_header(token_a),
        ).status_code
        == 404
    )

    # DB schema itself rejects cross-tenant composite FK references.
    bad_project = Project(
        agency_id=a1.id, client_id=c2.id, name="Cross-tenant hack"
    )
    db.add(bad_project)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# FS-EC-2: Clients never see internal tasks, comments, files, search hits, or dashboard stats.
def test_fs_ec_2_internal_content_never_leaks_to_client(
    client: TestClient, db: Session
) -> None:
    a1 = Agency(name="Alpha", slug="alpha")
    db.add(a1)
    db.flush()

    c_acme = Client(agency_id=a1.id, name="Acme")
    db.add(c_acme)
    db.flush()

    proj = Project(agency_id=a1.id, client_id=c_acme.id, name="Acme Portal")
    db.add(proj)
    db.flush()

    admin_user = User(
        email="admin@alpha.com",
        password_hash=hash_password("pass123"),
        full_name="Admin",
    )
    client_user = User(
        email="client@acme.com",
        password_hash=hash_password("pass123"),
        full_name="Client",
    )
    db.add_all([admin_user, client_user])
    db.flush()

    db.add(
        Membership(
            user_id=admin_user.id,
            agency_id=a1.id,
            role=MembershipRole.AGENCY_ADMIN,
        )
    )
    db.add(
        Membership(
            user_id=client_user.id,
            agency_id=a1.id,
            role=MembershipRole.CLIENT_USER,
            client_id=c_acme.id,
        )
    )

    t_pub = Task(
        agency_id=a1.id,
        project_id=proj.id,
        title="Public Hero",
        status=TaskStatus.IN_REVIEW,
        visibility=VisibilityLevel.CLIENT_VISIBLE,
    )
    t_int = Task(
        agency_id=a1.id,
        project_id=proj.id,
        title="Secret Margin",
        description="Confidential budget",
        status=TaskStatus.TODO,
        visibility=VisibilityLevel.INTERNAL,
    )
    db.add_all([t_pub, t_int])
    db.flush()

    db.add_all(
        [
            Comment(
                agency_id=a1.id,
                task_id=t_pub.id,
                author_id=admin_user.id,
                body="Public update",
                visibility=VisibilityLevel.CLIENT_VISIBLE,
            ),
            Comment(
                agency_id=a1.id,
                task_id=t_pub.id,
                author_id=admin_user.id,
                body="Internal margin note",
                visibility=VisibilityLevel.INTERNAL,
            ),
            TimeEntry(
                agency_id=a1.id,
                task_id=t_pub.id,
                user_id=admin_user.id,
                duration_minutes=60,
                logged_date=date.today(),
            ),
            TimeEntry(
                agency_id=a1.id,
                task_id=t_int.id,
                user_id=admin_user.id,
                duration_minutes=120,
                logged_date=date.today(),
            ),
        ]
    )
    db.commit()

    client_token = _login(client, "client", "client@acme.com", "pass123")[
        "access_token"
    ]
    admin_token = _login(client, "staff", "admin@alpha.com", "pass123")[
        "access_token"
    ]

    # Search and filter must exclude internal task.
    search_resp = client.get(
        "/api/v1/tasks?q=Confidential", headers=_auth_header(client_token)
    )
    assert search_resp.status_code == 200
    assert search_resp.json() == []

    list_resp = client.get("/api/v1/tasks", headers=_auth_header(client_token))
    assert [t["id"] for t in list_resp.json()] == [str(t_pub.id)]

    # Direct detail & comments on internal task return 404.
    assert (
        client.get(
            f"/api/v1/tasks/{t_int.id}", headers=_auth_header(client_token)
        ).status_code
        == 404
    )

    # Comments on public task only return client_visible comment.
    comments = client.get(
        f"/api/v1/tasks/{t_pub.id}/comments", headers=_auth_header(client_token)
    ).json()
    assert [c["body"] for c in comments] == ["Public update"]

    # Client cannot create tasks or change status (FS-3).
    assert (
        client.post(
            "/api/v1/tasks",
            json={"project_id": str(proj.id), "title": "Hack"},
            headers=_auth_header(client_token),
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/tasks/{t_pub.id}",
            json={"status": "done"},
            headers=_auth_header(client_token),
        ).status_code
        == 403
    )

    # Dashboard scopes counts and logged hours to visible tasks only (FS-6).
    dash_client = client.get(
        "/api/v1/dashboard", headers=_auth_header(client_token)
    ).json()
    assert dash_client[0]["task_counts"]["todo"] == 0
    assert dash_client[0]["task_counts"]["in_review"] == 1
    assert dash_client[0]["total_minutes_logged"] == 60

    dash_admin = client.get(
        "/api/v1/dashboard", headers=_auth_header(admin_token)
    ).json()
    assert dash_admin[0]["task_counts"]["todo"] == 1
    assert dash_admin[0]["total_minutes_logged"] == 180

    # File upload + client approval (FS-5).
    upload_resp = client.post(
        f"/api/v1/tasks/{t_pub.id}/files",
        files={"file": ("hero.txt", io.BytesIO(b"hero"), "text/plain")},
        data={"visibility": "client_visible"},
        headers=_auth_header(admin_token),
    )
    assert upload_resp.status_code == 201
    file_id = upload_resp.json()["id"]

    approve_resp = client.patch(
        f"/api/v1/files/{file_id}/approval",
        json={"approval_status": "approved"},
        headers=_auth_header(client_token),
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["approval_status"] == "approved"


# FS-EC-3: One email belongs to two agencies with different roles.
def test_fs_ec_3_one_person_two_agencies(client: TestClient, db: Session) -> None:
    a1 = Agency(name="Alpha", slug="alpha")
    a2 = Agency(name="Beta", slug="beta")
    db.add_all([a1, a2])
    db.flush()

    c1 = Client(agency_id=a1.id, name="Acme")
    db.add(c1)
    db.flush()

    u = User(
        email="multi@agencydesk.dev",
        password_hash=hash_password("pass123"),
        full_name="Kabir",
    )
    db.add(u)
    db.flush()

    db.add(
        Membership(
            user_id=u.id,
            agency_id=a1.id,
            role=MembershipRole.CLIENT_USER,
            client_id=c1.id,
        )
    )
    db.add(
        Membership(
            user_id=u.id,
            agency_id=a2.id,
            role=MembershipRole.AGENCY_MEMBER,
        )
    )
    db.commit()

    client_login = _login(client, "client", "multi@agencydesk.dev", "pass123")
    assert client_login["role"] == "client_user"
    assert client_login["agency_id"] == str(a1.id)

    staff_login = _login(client, "staff", "multi@agencydesk.dev", "pass123")
    assert staff_login["role"] == "agency_member"
    assert staff_login["agency_id"] == str(a2.id)


# FS-EC-4: Resending an invite never duplicates; accepting twice fails cleanly.
def test_fs_ec_4_invite_races(client: TestClient, db: Session) -> None:
    a1 = Agency(name="Alpha", slug="alpha")
    db.add(a1)
    db.flush()

    admin = User(
        email="admin@alpha.com",
        password_hash=hash_password("pass123"),
        full_name="Admin",
    )
    db.add(admin)
    db.flush()
    db.add(
        Membership(
            user_id=admin.id, agency_id=a1.id, role=MembershipRole.AGENCY_ADMIN
        )
    )
    db.commit()

    admin_token = _login(client, "staff", "admin@alpha.com", "pass123")[
        "access_token"
    ]

    r1 = client.post(
        "/api/v1/invites",
        json={"email": "new@alpha.com", "role": "agency_member"},
        headers=_auth_header(admin_token),
    )
    r2 = client.post(
        "/api/v1/invites",
        json={"email": "NEW@alpha.com", "role": "agency_member"},
        headers=_auth_header(admin_token),
    )
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    assert r1.json()["token"] != r2.json()["token"]

    pending_count = db.scalar(select(func.count(Invite.id)))
    assert pending_count == 1

    latest_token = r2.json()["token"]
    acc1 = client.post(
        "/api/v1/invites/accept",
        json={
            "token": latest_token,
            "password": "user123",
            "full_name": "New Member",
        },
    )
    assert acc1.status_code == 200

    acc2 = client.post(
        "/api/v1/invites/accept",
        json={
            "token": latest_token,
            "password": "user123",
            "full_name": "New Member",
        },
    )
    assert acc2.status_code == 409


# FS-EC-5: Removing a member mid-task unassigns open tasks, preserves done tasks, revokes JWTs.
def test_fs_ec_5_member_removed_mid_task(client: TestClient, db: Session) -> None:
    a1 = Agency(name="Alpha", slug="alpha")
    db.add(a1)
    db.flush()

    c1 = Client(agency_id=a1.id, name="Acme")
    db.add(c1)
    db.flush()

    proj = Project(agency_id=a1.id, client_id=c1.id, name="Alpha Proj")
    db.add(proj)
    db.flush()

    admin = User(
        email="admin@alpha.com",
        password_hash=hash_password("pass123"),
        full_name="Admin",
    )
    member = User(
        email="member@alpha.com",
        password_hash=hash_password("pass123"),
        full_name="Member",
    )
    db.add_all([admin, member])
    db.flush()

    db.add(
        Membership(
            user_id=admin.id, agency_id=a1.id, role=MembershipRole.AGENCY_ADMIN
        )
    )
    db.add(
        Membership(
            user_id=member.id, agency_id=a1.id, role=MembershipRole.AGENCY_MEMBER
        )
    )
    db.add(ProjectMember(agency_id=a1.id, project_id=proj.id, user_id=member.id))

    t_open = Task(
        agency_id=a1.id,
        project_id=proj.id,
        title="Open Task",
        status=TaskStatus.IN_PROGRESS,
        assignee_id=member.id,
    )
    t_done = Task(
        agency_id=a1.id,
        project_id=proj.id,
        title="Completed Task",
        status=TaskStatus.DONE,
        assignee_id=member.id,
    )
    db.add_all([t_open, t_done])
    db.commit()

    admin_token = _login(client, "staff", "admin@alpha.com", "pass123")[
        "access_token"
    ]
    member_token = _login(client, "staff", "member@alpha.com", "pass123")[
        "access_token"
    ]

    del_resp = client.delete(
        f"/api/v1/members/{member.id}", headers=_auth_header(admin_token)
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["unassigned_tasks_count"] == 1

    # Member's existing JWT is rejected immediately on the next request.
    assert (
        client.get("/api/v1/projects", headers=_auth_header(member_token)).status_code
        == 401
    )

    db.expire_all()
    assert db.get(Task, t_open.id).assignee_id is None
    assert db.get(Task, t_done.id).assignee_id == member.id
