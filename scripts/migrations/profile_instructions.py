"""Freeze only published instructions whose bytes would change under block deduplication."""

from pathlib import Path

from apps.api import chat_prompt, db
from apps.api.profile_schema import profile_for


def migrate(conn):
    conn.execute(
        (Path(db.__file__).parent / "101_profile_instructions.sql").read_text()
    )
    for version in conn.execute("SELECT id, profile FROM effective_profile_versions"):
        profile = profile_for(version)
        original = chat_prompt.agents_markdown(profile, deduplicate=False)
        if original != chat_prompt.agents_markdown(profile):
            conn.execute(
                "INSERT INTO historical_profile_instructions VALUES (%s,%s)",
                (version["id"], original),
            )
    conn.execute("INSERT INTO pao_migrations(version) VALUES(101)")
