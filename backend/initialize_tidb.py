
import os
from getpass import getpass
from sqlalchemy.engine import URL

host = input("TiDB hostname: ").strip()
username = input("TiDB username: ").strip()
password = getpass("TiDB password (hidden): ")

url = URL.create(
    "mysql+pymysql",
    username=username,
    password=password,
    host=host,
    port=4000,
    database="campaigniq",
    query={
        "ssl_verify_cert": "true",
        "ssl_verify_identity": "true"
    }
)

os.environ["DATABASE_URL"] = url.render_as_string(
    hide_password=False
)

try:
    from app.database import init_db, engine
    from sqlalchemy import inspect

    print("\nInitializing CampaignIQ schema...")

    init_db()

    inspector = inspect(engine)
    tables = sorted(inspector.get_table_names())

    print("\nCreated/verified tables:")
    for table in tables:
        print("-", table)

    expected = {
        "users", "customers", "campaigns",
        "predictions", "assignments",
        "call_logs", "followups"
    }

    missing = expected - set(tables)

    if missing:
        print("\nMissing tables:", missing)
    else:
        print("\nSUCCESS: All seven CampaignIQ tables exist.")

    engine.dispose()

except Exception as error:
    print("\nInitialization failed:", type(error).__name__)
    print(str(error))
