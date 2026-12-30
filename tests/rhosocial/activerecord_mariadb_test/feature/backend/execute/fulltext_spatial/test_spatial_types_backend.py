# tests/rhosocial/activerecord_mariadb_test/feature/backend/execute/fulltext_spatial/test_spatial_types_backend.py
"""
MariaDB spatial data type integration tests using real database connection.

This module tests the MariaDB-specific spatial data type functionality with actual database operations.
Tests use the dialect mixin methods to generate SQL, validating our implementation.
"""
import pytest

from rhosocial.activerecord.backend.impl.mariadb.expression.types import (
    MariaDBPointType,
)


class TestSpatialTypes:
    """Synchronous tests for MariaDB spatial types with real database."""

    def test_spatial_type_rendering(self, mariadb_backend):
        """Test that every spatial type class renders its MariaDB word."""
        from rhosocial.activerecord.backend.impl.mariadb.expression import types as maria_types

        dialect = mariadb_backend.dialect
        cases = (
            (maria_types.MariaDBGeometryType, "GEOMETRY"),
            (maria_types.MariaDBPointType, "POINT"),
            (maria_types.MariaDBLineStringType, "LINESTRING"),
            (maria_types.MariaDBPolygonType, "POLYGON"),
            (maria_types.MariaDBMultiPointType, "MULTIPOINT"),
            (maria_types.MariaDBMultiLineStringType, "MULTILINESTRING"),
            (maria_types.MariaDBMultiPolygonType, "MULTIPOLYGON"),
            (maria_types.MariaDBGeometryCollectionType, "GEOMETRYCOLLECTION"),
        )
        for type_class, word in cases:
            sql, _ = type_class(dialect).to_sql()
            assert sql == word, f"{type_class.__name__} should render {word}"

    def test_supports_spatial_index_detection(self, mariadb_backend):
        """Test that dialect correctly detects SPATIAL index support."""
        dialect = mariadb_backend.dialect

        if dialect.version >= (5, 7, 0):
            assert dialect.supports_spatial_index()
        else:
            assert not dialect.supports_spatial_index()

    def test_supports_geojson_detection(self, mariadb_backend):
        """Test that dialect correctly detects GeoJSON support."""
        dialect = mariadb_backend.dialect

        if dialect.version >= (5, 7, 5):
            assert dialect.supports_geojson()
        else:
            assert not dialect.supports_geojson()

    def test_formatted_ref_system_id_is_accepted_by_the_server(self, mariadb_backend):
        """The declared reference system renders as the server's own spelling.

        The formatter used to render ``SRID n`` (MySQL's spelling); every
        measured MariaDB rejects that with errno 1064. This creates the column
        from the formatter's output -- the check that defect fails -- and reads
        the declaration back from ``I_S.GEOMETRY_COLUMNS.SRID``, where a
        spatial column's reference system lives: ``COLUMN_TYPE`` reports the
        bare ``point``.
        """
        dialect = mariadb_backend.dialect
        ddl, params = dialect.format_data_type(MariaDBPointType(dialect, 4326))
        assert params == ()
        assert ddl == "POINT REF_SYSTEM_ID=4326"

        table = "test_spatial_type_srid"
        try:
            mariadb_backend.execute(f"DROP TABLE IF EXISTS {table}")
            mariadb_backend.execute(
                f"CREATE TABLE {table} (id INT PRIMARY KEY, location {ddl})"
            )

            reported = mariadb_backend.execute(
                "SELECT COLUMN_TYPE AS t FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s "
                "AND COLUMN_NAME = 'location'",
                (table,),
            )
            assert reported.data[0]["t"] == "point"

            view = mariadb_backend.execute(
                "SELECT SRID AS srid FROM information_schema.GEOMETRY_COLUMNS "
                "WHERE G_TABLE_SCHEMA = DATABASE() AND G_TABLE_NAME = %s "
                "AND G_GEOMETRY_COLUMN = 'location'",
                (table,),
            )
            assert view.data[0]["srid"] == 4326
        finally:
            mariadb_backend.execute(f"DROP TABLE IF EXISTS {table}")

    def test_format_spatial_literal_without_srid(self, mariadb_backend):
        """Test format_spatial_literal generates correct SQL without SRID."""
        mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_spatial_literal (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY
            )
        """)

        dialect = mariadb_backend.dialect
        sql, params = dialect._format_spatial_literal_parts('POINT(5 5)')

        mariadb_backend.execute(
            f"INSERT INTO test_spatial_literal (location) VALUES ({sql})",
            params
        )

        result = mariadb_backend.execute(
            "SELECT ST_AsText(location) as wkt FROM test_spatial_literal WHERE id = 1"
        )

        assert 'POINT(5 5)' in result.data[0]['wkt']

        mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_spatial_literal")

    def test_format_spatial_literal_with_srid(self, mariadb_backend):
        """Test format_spatial_literal generates correct SQL with SRID."""
        mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_spatial_srid (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY
            )
        """)

        dialect = mariadb_backend.dialect
        sql, params = dialect._format_spatial_literal_parts('POINT(10 20)', 4326)

        mariadb_backend.execute(
            f"INSERT INTO test_spatial_srid (location) VALUES ({sql})",
            params
        )

        result = mariadb_backend.execute(
            "SELECT ST_SRID(location) as srid, ST_AsText(location) as wkt FROM test_spatial_srid WHERE id = 1"
        )

        assert result.data[0]['srid'] == 4326
        assert 'POINT(10 20)' in result.data[0]['wkt']

        mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_spatial_srid")

    def test_format_st_geom_from_text_without_srid(self, mariadb_backend):
        """Test format_st_geom_from_text_expression generates correct SQL without SRID."""
        dialect = mariadb_backend.dialect
        sql, params = dialect._format_spatial_literal_parts('POINT(3 4)')

        result = mariadb_backend.execute(
            f"SELECT ST_AsText({sql}) as wkt",
            params
        )

        assert 'POINT(3 4)' in result.data[0]['wkt']

    def test_format_st_geom_from_text_with_srid(self, mariadb_backend):
        """Test format_st_geom_from_text_expression generates correct SQL with SRID."""
        dialect = mariadb_backend.dialect
        sql, params = dialect._format_spatial_literal_parts('POINT(1 1)', 4326)

        result = mariadb_backend.execute(
            f"SELECT ST_SRID({sql}) as srid",
            params
        )

        assert result.data[0]['srid'] == 4326

    def test_format_st_as_text(self, mariadb_backend):
        """ST_AsText formats the column through its own node."""
        mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_astext (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY
            )
        """)

        mariadb_backend.execute(
            "INSERT INTO test_astext (location) VALUES (ST_GeomFromText('POINT(7 8)'))"
        )

        dialect = mariadb_backend.dialect
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.impl.mariadb.functions.spatial import (
            st_as_text,
        )

        sql, params = st_as_text(dialect, Column(dialect, 'location')).to_sql()

        result = mariadb_backend.execute(
            f"SELECT {sql} as wkt FROM test_astext",
            params
        )

        assert 'POINT(7 8)' in result.data[0]['wkt']

        mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_astext")

    def test_format_st_as_geojson(self, mariadb_backend):
        """ST_AsGeoJSON formats the column through its own node."""
        dialect = mariadb_backend.dialect
        if hasattr(dialect, 'supports_geojson') and not dialect.supports_geojson():
            pytest.skip("GeoJSON not supported in this MariaDB version")

        mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_geojson (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY
            )
        """)

        mariadb_backend.execute(
            "INSERT INTO test_geojson (location) VALUES (ST_GeomFromText('POINT(2 3)'))"
        )

        dialect = mariadb_backend.dialect
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.impl.mariadb.functions.spatial import (
            st_as_geojson,
        )

        sql, params = st_as_geojson(dialect, Column(dialect, 'location')).to_sql()

        result = mariadb_backend.execute(
            f"SELECT {sql} as geojson FROM test_geojson",
            params
        )

        assert 'type' in result.data[0]['geojson']
        assert 'Point' in result.data[0]['geojson']

        mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_geojson")

    def test_format_st_distance(self, mariadb_backend):
        """Test format_st_distance_expression generates correct SQL."""
        dialect = mariadb_backend.dialect

        point1_sql, point1_params = dialect._format_spatial_literal_parts('POINT(0 0)')
        point2_sql, point2_params = dialect._format_spatial_literal_parts('POINT(3 4)')

        distance_sql = f"ST_Distance({point1_sql}, {point2_sql})"

        result = mariadb_backend.execute(
            f"SELECT {distance_sql} as distance",
            point1_params + point2_params
        )

        assert abs(result.data[0]['distance'] - 5.0) < 0.001

    def test_format_st_within(self, mariadb_backend):
        """Test format_st_within_expression generates correct SQL."""
        dialect = mariadb_backend.dialect

        point_sql, point_params = dialect._format_spatial_literal_parts('POINT(5 5)')
        polygon_sql, polygon_params = dialect._format_spatial_literal_parts(
            'POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))'
        )

        within_sql = f"ST_Within({point_sql}, {polygon_sql})"

        result = mariadb_backend.execute(
            f"SELECT {within_sql} as is_within",
            point_params + polygon_params
        )

        assert result.data[0]['is_within'] == 1

    def test_format_st_contains(self, mariadb_backend):
        """Test format_st_contains_expression generates correct SQL."""
        dialect = mariadb_backend.dialect

        polygon_sql, polygon_params = dialect._format_spatial_literal_parts(
            'POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))'
        )
        point_sql, point_params = dialect._format_spatial_literal_parts('POINT(5 5)')

        contains_sql = f"ST_Contains({polygon_sql}, {point_sql})"

        result = mariadb_backend.execute(
            f"SELECT {contains_sql} as contains_point",
            polygon_params + point_params
        )

        assert result.data[0]['contains_point'] == 1

    def test_format_create_spatial_index(self, mariadb_backend):
        """Test format_create_spatial_index generates valid SQL."""
        dialect = mariadb_backend.dialect
        if hasattr(dialect, 'supports_spatial_index') and not dialect.supports_spatial_index():
            pytest.skip("SPATIAL index not supported in this MariaDB version")

        mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_spatial_idx (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(100),
                location GEOMETRY NOT NULL
            )
        """)

        dialect = mariadb_backend.dialect
        index_sql, params = dialect._format_create_spatial_index_parts(
            'idx_location', 'test_spatial_idx', 'location'
        )

        mariadb_backend.execute(index_sql)

        insert_sql, insert_params = dialect._format_spatial_literal_parts('POINT(1 1)')
        mariadb_backend.execute(
            f"INSERT INTO test_spatial_idx (name, location) VALUES ('test', {insert_sql})",
            insert_params
        )

        result = mariadb_backend.execute(
            "SELECT COUNT(*) as cnt FROM test_spatial_idx"
        )

        assert result.data[0]['cnt'] == 1

        mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_spatial_idx")


class TestAsyncSpatialTypes:
    """Asynchronous tests for MariaDB spatial types with real database."""

    @pytest.mark.asyncio
    async def test_async_spatial_type_rendering(self, async_mariadb_backend):
        """Test that spatial types render their MariaDB words (async)."""
        from rhosocial.activerecord.backend.impl.mariadb.expression import types as maria_types

        dialect = async_mariadb_backend.dialect
        for type_class, word in (
            (maria_types.MariaDBGeometryType, "GEOMETRY"),
            (maria_types.MariaDBPointType, "POINT"),
        ):
            sql, _ = type_class(dialect).to_sql()
            assert sql == word, f"{type_class.__name__} should render {word}"

    @pytest.mark.asyncio
    async def test_async_format_spatial_literal(self, async_mariadb_backend):
        """Test format_spatial_literal generates correct SQL (async)."""
        await async_mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_async_spatial (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY
            )
        """)

        dialect = async_mariadb_backend.dialect
        sql, params = dialect._format_spatial_literal_parts('POINT(5 5)')

        await async_mariadb_backend.execute(
            f"INSERT INTO test_async_spatial (location) VALUES ({sql})",
            params
        )

        result = await async_mariadb_backend.execute(
            "SELECT ST_AsText(location) as wkt FROM test_async_spatial WHERE id = 1"
        )

        assert 'POINT(5 5)' in result.data[0]['wkt']

        await async_mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_async_spatial")

    @pytest.mark.asyncio
    async def test_async_format_st_geom_from_text(self, async_mariadb_backend):
        """Test format_st_geom_from_text_expression generates correct SQL (async)."""
        dialect = async_mariadb_backend.dialect
        sql, params = dialect._format_spatial_literal_parts('POINT(10 20)', 4326)

        result = await async_mariadb_backend.execute(
            f"SELECT ST_SRID({sql}) as srid",
            params
        )

        assert result.data[0]['srid'] == 4326

    @pytest.mark.asyncio
    async def test_async_format_st_distance(self, async_mariadb_backend):
        """Test format_st_distance_expression generates correct SQL (async)."""
        dialect = async_mariadb_backend.dialect

        point1_sql, point1_params = dialect._format_spatial_literal_parts('POINT(0 0)')
        point2_sql, point2_params = dialect._format_spatial_literal_parts('POINT(3 4)')

        distance_sql = f"ST_Distance({point1_sql}, {point2_sql})"

        result = await async_mariadb_backend.execute(
            f"SELECT {distance_sql} as distance",
            point1_params + point2_params
        )

        assert abs(result.data[0]['distance'] - 5.0) < 0.001

    @pytest.mark.asyncio
    async def test_async_format_st_within(self, async_mariadb_backend):
        """Test format_st_within_expression generates correct SQL (async)."""
        dialect = async_mariadb_backend.dialect

        point_sql, point_params = dialect._format_spatial_literal_parts('POINT(5 5)')
        polygon_sql, polygon_params = dialect._format_spatial_literal_parts(
            'POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))'
        )

        within_sql = f"ST_Within({point_sql}, {polygon_sql})"

        result = await async_mariadb_backend.execute(
            f"SELECT {within_sql} as is_within",
            point_params + polygon_params
        )

        assert result.data[0]['is_within'] == 1

    @pytest.mark.asyncio
    async def test_async_format_st_as_geojson(self, async_mariadb_backend):
        """ST_AsGeoJSON formats the column through its own node (async)."""
        dialect = async_mariadb_backend.dialect
        if hasattr(dialect, 'supports_geojson') and not dialect.supports_geojson():
            pytest.skip("GeoJSON not supported in this MariaDB version")

        await async_mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_async_geojson (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY
            )
        """)

        await async_mariadb_backend.execute(
            "INSERT INTO test_async_geojson (location) VALUES (ST_GeomFromText('POINT(1 2)'))"
        )

        dialect = async_mariadb_backend.dialect
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.impl.mariadb.functions.spatial import (
            st_as_geojson,
        )

        sql, params = st_as_geojson(dialect, Column(dialect, 'location')).to_sql()

        result = await async_mariadb_backend.execute(
            f"SELECT {sql} as geojson FROM test_async_geojson",
            params
        )

        assert 'Point' in result.data[0]['geojson']

        await async_mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_async_geojson")

    @pytest.mark.asyncio
    async def test_async_format_create_spatial_index(self, async_mariadb_backend):
        """Test format_create_spatial_index generates valid SQL (async)."""
        dialect = async_mariadb_backend.dialect
        if hasattr(dialect, 'supports_spatial_index') and not dialect.supports_spatial_index():
            pytest.skip("SPATIAL index not supported in this MariaDB version")

        await async_mariadb_backend.execute("""
            CREATE TEMPORARY TABLE test_async_idx (
                id INT AUTO_INCREMENT PRIMARY KEY,
                location GEOMETRY NOT NULL
            )
        """)

        dialect = async_mariadb_backend.dialect
        index_sql, _ = dialect._format_create_spatial_index_parts(
            'idx_loc', 'test_async_idx', 'location'
        )

        await async_mariadb_backend.execute(index_sql)

        insert_sql, insert_params = dialect._format_spatial_literal_parts('POINT(1 1)')
        await async_mariadb_backend.execute(
            f"INSERT INTO test_async_idx (location) VALUES ({insert_sql})",
            insert_params
        )

        result = await async_mariadb_backend.execute(
            "SELECT COUNT(*) as cnt FROM test_async_idx"
        )

        assert result.data[0]['cnt'] == 1

        await async_mariadb_backend.execute("DROP TEMPORARY TABLE IF EXISTS test_async_idx")
