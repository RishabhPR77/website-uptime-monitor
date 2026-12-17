import os
import subprocess
import sys

from sqlalchemy import inspect

from uptimeguard.db import make_engine


def test_alembic_upgrade_idempotence_and_schema(tmp_path):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url, "APP_ENV": "development"}
    for command in (["upgrade", "head"], ["upgrade", "head"], ["check"]):
        subprocess.run([sys.executable, "-m", "alembic", *command], env=env, check=True)
    engine = make_engine(url)
    assert {"monitors", "checks", "incidents", "notifications", "alert_links"} <= set(
        inspect(engine).get_table_names()
    )
    engine.dispose()
