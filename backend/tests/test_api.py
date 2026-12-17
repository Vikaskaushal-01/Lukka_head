from tests.conftest import h, register


async def test_register_login_refresh(client):
    await register(client, "Ada_L")
    dup = await client.post(
        "/api/auth/register",
        json={"username": "ada_l", "email": "other@example.com", "password": "s3cret-pass"},
    )
    assert dup.status_code == 409

    bad = await client.post("/api/auth/login", json={"login": "ada_l", "password": "wrong"})
    assert bad.status_code == 401

    ok = await client.post(
        "/api/auth/login", json={"login": "ADA_L@example.com", "password": "s3cret-pass"}
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "ada_l"

    # refresh cookie was set by login (cookie path is /api/auth)
    refreshed = await client.post("/api/auth/refresh")
    assert refreshed.status_code == 200
    me = await client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    )
    assert me.json()["email"] == "ada_l@example.com"


async def test_unauthenticated_is_rejected(client):
    assert (await client.get("/api/users/me")).status_code == 401
    assert (
        await client.get("/api/users/me", headers={"Authorization": "Bearer junk"})
    ).status_code == 401


async def test_profile_follow_and_discovery(client):
    ada = await register(client, "ada")
    await register(client, "linus")
    await client.patch(
        "/api/users/me", headers=h(ada), json={"skills": ["Python", "rust", "python"]}
    )
    me = (await client.get("/api/users/me", headers=h(ada))).json()
    assert me["skills"] == ["python", "rust"]

    linus = await register(client, "grace")
    assert (await client.post("/api/users/ada/follow", headers=h(linus))).status_code == 204
    profile = (await client.get("/api/users/ada", headers=h(linus))).json()
    assert profile["followers"] == 1 and profile["is_following"] is True

    found = (await client.get("/api/users?skill=rust", headers=h(linus))).json()
    assert [u["username"] for u in found] == ["ada"]


async def test_community_lifecycle_and_permissions(client):
    owner = await register(client, "owner")
    member = await register(client, "member")

    created = await client.post(
        "/api/communities", headers=h(owner), json={"name": "StudyGen", "description": "AI notes"}
    )
    assert created.status_code == 201
    c = created.json()
    assert c["slug"] == "studygen" and c["my_role"] == "owner"
    assert {ch["name"] for ch in c["channels"]} == {"announcements", "general", "help", "lounge"}

    # outsider sees the community but no channels until they join
    peek = (await client.get("/api/communities/studygen", headers=h(member))).json()
    assert peek["my_role"] is None and peek["channels"] == []

    joined = (await client.post("/api/communities/studygen/join", headers=h(member))).json()
    assert joined["my_role"] == "member" and joined["member_count"] == 2

    general = next(ch for ch in joined["channels"] if ch["name"] == "general")
    announcements = next(ch for ch in joined["channels"] if ch["name"] == "announcements")

    # members can't post announcements or create channels
    r = await client.post(
        f"/api/channels/{announcements['id']}/messages", headers=h(member), json={"content": "hi"}
    )
    assert r.status_code == 403
    r = await client.post(
        "/api/communities/studygen/channels", headers=h(member), json={"name": "random"}
    )
    assert r.status_code == 403

    # messaging + history pagination
    for i in range(5):
        r = await client.post(
            f"/api/channels/{general['id']}/messages", headers=h(member), json={"content": f"m{i}"}
        )
        assert r.status_code == 201
    page = (
        await client.get(f"/api/channels/{general['id']}/messages?limit=2", headers=h(owner))
    ).json()
    assert [m["content"] for m in page] == ["m4", "m3"]
    older = (
        await client.get(
            f"/api/channels/{general['id']}/messages?limit=10&before={page[-1]['id']}",
            headers=h(owner),
        )
    ).json()
    assert [m["content"] for m in older] == ["m2", "m1", "m0"]

    # only the author edits; moderators+ may delete
    msg_id = page[0]["id"]
    assert (
        await client.patch(f"/api/messages/{msg_id}", headers=h(owner), json={"content": "x"})
    ).status_code == 403
    assert (await client.delete(f"/api/messages/{msg_id}", headers=h(owner))).status_code == 204

    # role management
    member_id = joined["owner_id"]  # owner's id, used below to check outranking
    me_member = (await client.get("/api/users/me", headers=h(member))).json()
    r = await client.patch(
        f"/api/communities/studygen/members/{me_member['id']}",
        headers=h(owner),
        json={"role": "moderator"},
    )
    assert r.status_code == 200 and r.json()["role"] == "moderator"
    r = await client.delete(f"/api/communities/studygen/members/{member_id}", headers=h(member))
    assert r.status_code == 403  # can't kick the owner

    feed = (await client.get("/api/communities/studygen/activity", headers=h(owner))).json()
    assert [e["kind"] for e in feed] == ["member.joined", "community.created"]


async def test_private_community_is_hidden(client):
    owner = await register(client, "owner")
    stranger = await register(client, "stranger")
    await client.post(
        "/api/communities", headers=h(owner), json={"name": "Secret Lab", "is_public": False}
    )
    assert (await client.get("/api/communities/secret-lab", headers=h(stranger))).status_code == 404
    assert (
        await client.post("/api/communities/secret-lab/join", headers=h(stranger))
    ).status_code == 404
    explore = (await client.get("/api/communities", headers=h(stranger))).json()
    assert explore == []


async def test_repo_issue_with_discussion_thread(client):
    owner = await register(client, "owner")
    dev = await register(client, "dev")
    await client.post("/api/communities", headers=h(owner), json={"name": "StudyGen"})
    await client.post("/api/communities/studygen/join", headers=h(dev))

    r = await client.post(
        "/api/communities/studygen/repos", headers=h(owner), json={"name": "studygen-api"}
    )
    assert r.status_code == 201
    r = await client.post(
        "/api/communities/studygen/repos", headers=h(owner), json={"name": "studygen-api"}
    )
    assert r.status_code == 409

    issues = []
    for title in ["Login is broken", "Add dark mode"]:
        r = await client.post(
            "/api/communities/studygen/repos/studygen-api/issues",
            headers=h(dev),
            json={"title": title},
        )
        assert r.status_code == 201
        issues.append(r.json())
    assert [i["number"] for i in issues] == [1, 2]

    # the issue's discussion thread is a real channel, hidden from the sidebar
    thread_id = issues[0]["channel_id"]
    r = await client.post(
        f"/api/channels/{thread_id}/messages", headers=h(owner), json={"content": "Repro steps?"}
    )
    assert r.status_code == 201
    community = (await client.get("/api/communities/studygen", headers=h(owner))).json()
    assert thread_id not in {c["id"] for c in community["channels"]}

    r = await client.patch(
        "/api/communities/studygen/repos/studygen-api/issues/1",
        headers=h(dev),
        json={"state": "closed"},
    )
    assert r.json()["state"] == "closed" and r.json()["closed_at"]
    open_issues = (
        await client.get("/api/communities/studygen/repos/studygen-api/issues", headers=h(dev))
    ).json()
    assert [i["number"] for i in open_issues] == [2]
