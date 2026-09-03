from app.main import app


def test_no_future_prediction_or_betting_routes_exist() -> None:
    paths = {
        str(path).lower()
        for route in app.routes
        if (path := getattr(route, "path", None)) is not None
    }
    forbidden_fragments = ("predict", "prediction", "future", "bet", "wager", "odds")
    assert not any(
        fragment in path for path in paths for fragment in forbidden_fragments
    )
    assert "/api/v1/research/replay" in paths
    assert "/api/v1/backtests" in paths


def test_openapi_documents_research_boundary() -> None:
    schema = app.openapi()
    description = schema["info"]["description"]
    assert "不提供未来期号码推荐" in description
