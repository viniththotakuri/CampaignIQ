
from getpass import getpass
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

host = input("TiDB Hostname: ").strip()
username = input("TiDB Username: ").strip()
password = getpass("TiDB Password (hidden): ")

url = URL.create(
    drivername="mysql+pymysql",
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

try:
    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300
    )

    with engine.connect() as conn:
        result = conn.execute(
            text("SELECT DATABASE(), VERSION()")
        )
        print("Connection successful!")
        print(result.fetchone())

    engine.dispose()

except Exception as error:
    print("Connection failed:", type(error).__name__)
    print(str(error))
