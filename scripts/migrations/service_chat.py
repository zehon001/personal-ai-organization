"""Historical seed upgrades 090 and 092, used only during database initialization."""

from psycopg.types.json import Jsonb

from apps.api import core, db

from .profile_before_a3 import SERVICE_BOTS, with_dsh_model
from .profile_cards import from_v1


def upgrade_service_seed(conn, slug, reason):
    """Publish a hybrid version for a built-in service that still uses the legacy profile."""
    bot = conn.execute(
        "SELECT * FROM bots WHERE slug=%s FOR UPDATE", (slug,)
    ).fetchone()
    if not bot or SERVICE_BOTS.get(bot["id"]) != slug or bot["lifecycle"] != "active":
        return
    old = (
        core.row(conn, "bot_profile_versions", bot["current_profile_version_id"])
        if bot["current_profile_version_id"]
        else None
    )
    if not old or old["profile_schema_version"] != 1 or old["version_number"] != 1:
        return
    profile = from_v1(bot, old["profile"])
    profile.runtime.response_mode = "hybrid"
    profile = with_dsh_model(profile)
    # These migrations predate card-based context section names. Preserve their stored
    # bytes and let 100 project the row, just as it does on an existing installation.
    raw = profile.model_dump(mode="json")
    raw["context"]["context_sections"] = [
        "role",
        "persona",
        "recent_messages",
        "current_user_message",
    ]
    new = conn.execute(
        """INSERT INTO bot_profile_versions(bot_id,version_number,profile_schema_version,profile,
                   legacy_profile,change_reason,created_by)
           SELECT %s,COALESCE(max(version_number),0)+1,2,%s,%s,%s,%s
           FROM bot_profile_versions WHERE bot_id=%s RETURNING *""",
        (bot["id"], Jsonb(raw), Jsonb(old["profile"]), reason, db.OWNER, bot["id"]),
    ).fetchone()
    conn.execute(
        "UPDATE bots SET current_profile_version_id=%s,updated_at=now() WHERE id=%s",
        (new["id"], bot["id"]),
    )
    db.emit(
        conn,
        "bot.profile.updated",
        "bot",
        bot["id"],
        payload={"profile_version_id": new["id"], "restored_from_id": None},
    )
    conn.execute(
        """UPDATE profile_drafts SET base_published_version_id=%s,profile=%s,
                  revision=revision+1,updated_at=now()
           WHERE bot_id=%s AND NOT dirty AND base_published_version_id=%s""",
        (new["id"], Jsonb(raw), bot["id"], old["id"]),
    )
    return bot, old, new


def upgrade_reporter_chat(conn):
    upgraded = upgrade_service_seed(
        conn, "dolphin-reporter", "报表成员的普通对话使用 DSH，报表命令查询项目数据"
    )
    if not upgraded:
        return
    bot, old, new = upgraded
    # These native-enabled conversations only used the seed's fixed service. Allocate the
    # first model turn on demand. Preserve model history, explicit closes and custom profiles.
    chats = conn.execute(
        """SELECT c.* FROM conversations c
           WHERE c.bot_id=%s AND c.profile_version_id=%s AND c.status='open'
             AND (c.dsh_session_id IS NOT NULL OR c.agent_state IS NOT NULL)
             AND (c.agent_state IS NULL OR c.agent_state IN ('provisioning','ready','runtime_unavailable'))
             AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND m.sender_id=c.bot_id
                 AND (m.content->>'runtime'='dsh' OR lower(m.content->>'source') IN ('demo','local_model')))
             AND NOT EXISTS (SELECT 1 FROM chat_invocations i WHERE i.conversation_id=c.id
                 AND i.bot_id=c.bot_id AND i.status IN ('queued','running'))
             AND NOT EXISTS (SELECT 1 FROM agent_sessions s JOIN agent_invocations i ON i.agent_session_id=s.id
                 WHERE s.bot_id=c.bot_id AND s.conversation_id=c.id)
           FOR UPDATE""",
        (bot["id"], old["id"]),
    ).fetchall()
    for chat in chats:
        for row in conn.execute(
            "SELECT * FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND closed_at IS NULL FOR UPDATE",
            (chat["id"], bot["id"]),
        ).fetchall():
            conn.execute(
                "UPDATE agent_sessions SET status='closed',closed_at=now() WHERE id=%s",
                (row["id"],),
            )
            if row["native_workspace_id"]:
                conn.execute(
                    "INSERT INTO agent_session_archives(agent_session_id) VALUES(%s) ON CONFLICT DO NOTHING",
                    (row["id"],),
                )
        conn.execute(
            """UPDATE conversations SET profile_version_id=%s,agent_state='provisioning',
               dsh_workspace_id=NULL,dsh_session_id=NULL,dsh_selection=NULL WHERE id=%s""",
            (new["id"], chat["id"]),
        )
        db.emit(
            conn,
            "conversation.profile.upgraded",
            "conversation",
            chat["id"],
            project=chat["project_id"],
            payload={
                "previous_profile_version_id": old["id"],
                "profile_version_id": new["id"],
                "previous_native_session_id": chat["dsh_session_id"],
                "previous_native_workspace_id": chat["dsh_workspace_id"],
            },
        )
