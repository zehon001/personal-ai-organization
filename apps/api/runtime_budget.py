"""Read the core organization's daily usage without claiming a runtime lease."""

MAX_DAILY_INVOCATIONS = 240
MAX_DAILY_OUTPUT_TOKENS = 240_000


def daily_usage(conn, owner_id):
    return conn.execute(
        """SELECT count(*) AS requests,coalesce(sum((i.usage_json->>'output_tokens')::bigint),0) AS tokens
        FROM agent_invocations i JOIN agent_sessions s ON i.agent_session_id=s.id WHERE s.owner_id=%s
        AND i.started_at>=now()-interval '24 hours'""",
        (owner_id,),
    ).fetchone()
