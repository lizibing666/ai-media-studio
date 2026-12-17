"""Create the local workspace. Safe to run more than once."""

from sqlalchemy.orm import Session

from app.bootstrap.local_workspace import initialize_local_workspace
from app.db.session import create_db_engine


def main() -> None:
    engine = create_db_engine()
    try:
        with Session(engine) as session:
            result = initialize_local_workspace(session)
    finally:
        engine.dispose()
    print(f"id={result.id}")
    print(f"slug={result.slug}")
    print(f"name={result.name}")
    print(f"status={result.status}")
    print("created" if result.created else "exists")


if __name__ == "__main__":
    main()
