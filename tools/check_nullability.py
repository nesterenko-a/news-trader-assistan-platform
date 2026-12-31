import asyncio

from sqlalchemy import Connection, inspect

from app.db.connection import engine
from app.db.models import Base


def compare_nullability(connection: Connection) -> list[str]:
    actual = {
        (table, column["name"]): column["nullable"]
        for (_, table), columns in inspect(connection).get_multi_columns().items()
        if table not in {"databasechangelog", "databasechangeloglock"}
        for column in columns
    }
    expected = {
        (table.name, column.name): column.nullable
        for table in Base.metadata.tables.values()
        for column in table.columns
    }
    labels = {True: "NULL", False: "NOT NULL", None: "отсутствует"}
    return [
        f"{key[0]}.{key[1]} — ORM {labels[expected.get(key)]}, БД {labels[actual.get(key)]}"
        for key in sorted(actual.keys() | expected.keys())
        if actual.get(key) != expected.get(key)
    ]


async def main() -> None:
    try:
        async with engine.connect() as connection:
            differences = await connection.run_sync(compare_nullability)
    finally:
        await engine.dispose()
    if differences:
        raise SystemExit("\n".join(differences))
    print("Состав столбцов и допустимость NULL совпадают с ORM.")


if __name__ == "__main__":
    asyncio.run(main())
