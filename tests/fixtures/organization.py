"""Build the historical test organization through the same A5 import used for saved data."""

from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from apps.api import db, workspace_domain
from scripts.import_history import migrate_data
from scripts.migrations.initialize_before_empty import migrate


def legacy_graph(*, customize_revision_99=None):
    source_schema = "pao_fixture_" + uuid4().hex
    with psycopg.connect(db.dsn(), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(source_schema)))
        try:
            with psycopg.connect(db.dsn(), row_factory=dict_row) as source:
                source.execute(
                    sql.SQL("SET search_path TO {}").format(
                        sql.Identifier(source_schema)
                    )
                )
                if customize_revision_99 is not None:
                    migrate(connection=source, target_version=99)
                    customize_revision_99(source)
                migrate(connection=source)
                source.commit()
                source.execute("SET LOCAL TIME ZONE 'UTC'")
                with db.command() as target:
                    migrate_data(
                        source,
                        target,
                        110,
                        workspace_domain.configured_root(),
                        {},
                        "0" * 64,
                    )
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(source_schema))
            )


if __name__ == "__main__":
    legacy_graph()
