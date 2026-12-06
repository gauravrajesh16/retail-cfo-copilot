import os
import tempfile
import pytest

@pytest.fixture(autouse=True)
def isolated_demo_database(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_PATH', str(tmp_path / 'retail_cfo_test.db'))
    import config
    config.DATABASE_PATH = str(tmp_path / 'retail_cfo_test.db')
    import db
    db.DATABASE_PATH = config.DATABASE_PATH
    db.init_db()
