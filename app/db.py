from sqlalchemy import create_engine

DB_USER = "postgres"
DB_PASS = "admin"      # tu password real
DB_HOST = "127.0.0.1"  # <- fuerza IPv4
DB_PORT = "5432"
DB_NAME = "pruebaS"

url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
engine = create_engine(url, future=True)
