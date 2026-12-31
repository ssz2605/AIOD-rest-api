"""The number of database queries of a taxonomy request must not grow with the number of terms."""

from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from database.model.ai_resource.industrial_sector import IndustrialSector
from database.session import DbSession


def _get_counting_queries(client: TestClient, engine: Engine) -> tuple[list, int]:
    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get("/industrial_sectors")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200, response.json()
    return response.json(), len(statements)


def _term(name: str, *children: IndustrialSector, official: bool = True) -> IndustrialSector:
    return IndustrialSector(
        name=name, definition=f"About {name}", official=official, children=list(children)
    )


def _expected(name: str, *subterms: dict) -> dict:
    # Empty lists of subterms are part of the response.
    return {"term": name, "definition": f"About {name}", "subterms": list(subterms)}


def test_taxonomy_query_count_does_not_grow(client: TestClient, engine: Engine):
    _, count_before = _get_counting_queries(client, engine)

    with DbSession() as session:
        session.add(_term("test-a", _term("test-a1", _term("test-a11")), _term("test-a2")))
        session.add(_term("test-b", _term("test-b1", official=False)))
        session.add(_term("test-c", _term("test-c1"), official=False))
        session.commit()

    terms, count_after = _get_counting_queries(client, engine)

    assert count_after == count_before, f"Queries: {count_before}, then {count_after}"
    # Unofficial terms are left out at the top level only.
    assert [term for term in terms if term["term"].startswith("test-")] == [
        _expected("test-a", _expected("test-a1", _expected("test-a11")), _expected("test-a2")),
        _expected("test-b", _expected("test-b1")),
    ]
