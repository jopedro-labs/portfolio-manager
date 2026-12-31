from __future__ import annotations

import core.analysis
import core.models
import core.portfolio_analytics
import core.projections
import core.scoring
import infra.database.connection


def test_core_package_exports() -> None:
    """Verify core domain modules export expected contracts."""
    assert core.models.Asset is not None
    assert core.scoring.score_stock is not None
    assert core.scoring.score_etf is not None
    assert core.projections.ProjectionEngine is not None
    assert infra.database.connection.get_connection is not None
    assert infra.database.connection.get_db_context is not None
