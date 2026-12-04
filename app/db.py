from sqlalchemy import create_engine, text


def connect(url):
    return create_engine(
        url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"},
    )


def execute(connection, statement, **values):
    return connection.execute(text(statement), values)


def find(connection, statement, **values):
    return execute(connection, statement, **values).mappings().one_or_none()


def audit(connection, *, account_id, device_id, action, request_id):
    execute(
        connection,
        """
        INSERT INTO blazeaudit.audit_events (account_id, device_id, action, outcome, request_id)
        VALUES (:account_id, :device_id, :action, 'success', :request_id)
        """,
        account_id=account_id,
        device_id=device_id,
        action=action,
        request_id=request_id,
    )
