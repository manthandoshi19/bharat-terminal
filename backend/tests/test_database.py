from sqlalchemy import Engine, inspect

from app.db.base import Base, NAMING_CONVENTION

EXPECTED_TABLES = {
    "users",
    "companies",
    "price_history",
    "watchlists",
    "watchlist_items",
    "price_alerts",
    "news_filings",
    "ai_conversations",
    "ai_messages",
    "market_indices",
    "index_history",
    "auth_sessions",
    "auth_refresh_tokens",
}


def test_database_connection_pragmas_and_pool_pre_ping(db_engine: Engine) -> None:
    assert getattr(db_engine.pool, "_pre_ping", False) is True

    with db_engine.connect() as first_connection:
        assert first_connection.exec_driver_sql("SELECT 1").scalar_one() == 1
        assert first_connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        assert first_connection.exec_driver_sql("PRAGMA journal_mode").scalar_one().lower() == "wal"

    # PRAGMAs are installed per connection, not just on the first one.
    with db_engine.connect() as second_connection:
        assert second_connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        assert second_connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one() == 5000


def test_all_model_tables_are_created(db_engine: Engine) -> None:
    inspector = inspect(db_engine)
    assert set(inspector.get_table_names()) == EXPECTED_TABLES
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_naming_conventions_are_applied(db_engine: Engine) -> None:
    assert Base.metadata.naming_convention == NAMING_CONVENTION
    inspector = inspect(db_engine)

    assert inspector.get_pk_constraint("companies")["name"] == "pk_companies"
    company_uniques = {
        constraint["name"] for constraint in inspector.get_unique_constraints("companies")
    }
    assert "uq_companies_symbol_exchange" in company_uniques
    assert "uq_companies_symbol" not in company_uniques

    price_checks = {
        constraint["name"] for constraint in inspector.get_check_constraints("price_history")
    }
    assert {
        "ck_price_history_open_positive",
        "ck_price_history_high_positive",
        "ck_price_history_low_positive",
        "ck_price_history_close_positive",
        "ck_price_history_high_low",
        "ck_price_history_high_open",
        "ck_price_history_high_close",
        "ck_price_history_low_open",
        "ck_price_history_low_close",
        "ck_price_history_volume_non_negative",
    } <= price_checks

    price_fks = inspector.get_foreign_keys("price_history")
    assert price_fks[0]["name"] == "fk_price_history_company_id_companies"
    assert price_fks[0]["options"].get("ondelete") == "CASCADE"

    index_fks = inspector.get_foreign_keys("index_history")
    assert index_fks[0]["name"] == "fk_index_history_index_id_market_indices"
    assert index_fks[0]["options"].get("ondelete") == "CASCADE"

    news_fks = inspector.get_foreign_keys("news_filings")
    assert news_fks[0]["options"].get("ondelete") == "SET NULL"

    auth_session_fks = inspector.get_foreign_keys("auth_sessions")
    assert auth_session_fks[0]["name"] == "fk_auth_sessions_user_id_users"
    assert auth_session_fks[0]["options"].get("ondelete") == "CASCADE"

    auth_token_fks = inspector.get_foreign_keys("auth_refresh_tokens")
    assert auth_token_fks[0]["name"] == (
        "fk_auth_refresh_tokens_session_id_auth_sessions"
    )
    assert auth_token_fks[0]["options"].get("ondelete") == "CASCADE"


def test_expected_indexes_exist(db_engine: Engine) -> None:
    inspector = inspect(db_engine)

    company_indexes = {index["name"] for index in inspector.get_indexes("companies")}
    assert {"ix_companies_exchange", "ix_companies_sector"} <= company_indexes

    price_indexes = {index["name"] for index in inspector.get_indexes("price_history")}
    assert {"ix_price_history_company_id", "ix_price_history_trade_date"} <= price_indexes

    news_indexes = {index["name"] for index in inspector.get_indexes("news_filings")}
    assert {
        "ix_news_filings_company_id",
        "ix_news_filings_category",
        "ix_news_filings_published_at",
    } <= news_indexes

    alert_indexes = {index["name"] for index in inspector.get_indexes("price_alerts")}
    assert {"ix_price_alerts_is_active", "ix_price_alerts_is_triggered"} <= alert_indexes

    index_master_indexes = {
        index["name"] for index in inspector.get_indexes("market_indices")
    }
    assert "ix_market_indices_exchange" in index_master_indexes

    index_history_indexes = {
        index["name"] for index in inspector.get_indexes("index_history")
    }
    assert {
        "ix_index_history_index_id",
        "ix_index_history_trade_date",
    } <= index_history_indexes

    auth_session_indexes = {
        index["name"] for index in inspector.get_indexes("auth_sessions")
    }
    assert {
        "ix_auth_sessions_user_id",
        "ix_auth_sessions_expires_at",
        "ix_auth_sessions_idle_expires_at",
    } <= auth_session_indexes

    auth_token_indexes = {
        index["name"] for index in inspector.get_indexes("auth_refresh_tokens")
    }
    assert {
        "ix_auth_refresh_tokens_session_id",
        "ix_auth_refresh_tokens_expires_at",
        "uq_auth_refresh_tokens_active_session",
    } <= auth_token_indexes
