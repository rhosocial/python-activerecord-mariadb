# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/types/test_spatial_types.py
"""
MariaDB spatial data type support tests.

This module tests MariaDB-specific spatial data type functionality including:
- Type support detection
- Spatial literal formatting
- Spatial function formatting
- SPATIAL index creation
"""
import pytest
from rhosocial.activerecord.backend.impl.mariadb.introspection.type_parser import MariaDBTypeParser
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    types as maria_types,
)
from rhosocial.activerecord.backend.impl.mariadb.expression.functions.spatial import (
    MariaDBSTGeomFromTextExpression,
    MariaDBSTDistanceExpression,
    MariaDBSTWithinExpression,
    MariaDBSTContainsExpression,
)


class TestSpatialTypeProtocol:
    """Test spatial data type formatting.

    The spatial vocabulary is a closed set of MariaDB type classes, so the
    check is the rendered word rather than a name-based probe: a dialect that
    can format ``POINT`` is one that supports it.
    """

    def test_spatial_types_render_their_mariadb_words(self):
        """Every spatial type class renders the word MariaDB documents."""
        dialect = MariaDBDialect(version=(10, 3, 0))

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
            sql, params = type_class(dialect).to_sql()
            assert sql == word, f"{type_class.__name__} should render {word}"
            assert params == ()

    def test_spatial_type_carries_srid(self):
        """``REF_SYSTEM_ID`` is MariaDB's spelling for a declared SRID."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = maria_types.MariaDBPointType(dialect, srid=4326).to_sql()
        assert sql == "POINT REF_SYSTEM_ID=4326"
        assert params == ()

    def test_supports_spatial_index(self):
        """Test SPATIAL index support - InnoDB SPATIAL index from MariaDB 10.2.2+."""
        dialect_102 = MariaDBDialect(version=(10, 3, 0))
        assert dialect_102.supports_spatial_index()

        dialect_103 = MariaDBDialect(version=(10, 3, 0))
        assert dialect_103.supports_spatial_index()

    def test_supports_geojson(self):
        """Test GeoJSON support - MariaDB supports ST_AsGeoJSON in all versions."""
        dialect_102 = MariaDBDialect(version=(10, 3, 0))
        assert dialect_102.supports_geojson()

        dialect_103 = MariaDBDialect(version=(10, 3, 0))
        assert dialect_103.supports_geojson()


class TestSpatialSRIDColumnAttribute:
    """The spatial ``srid`` is rendered and read with MariaDB's spelling.

    MariaDB's column attribute is ``REF_SYSTEM_ID=<n>``; ``SRID <n>`` is
    MySQL's spelling of the same idea and is rejected with errno 1064 by every
    MariaDB server measured (live on 10.2.44 and 13.1.1 for this change;
    10.6.28, 11.4.13, 11.8.9, 12.1.2 and 12.3.3 in the typed-columns
    investigation), so the rendered DDL no server accepted until it was
    corrected.
    """

    #: ``(word, class name)`` for the eight spatial classes that carry ``srid``.
    SPATIAL = (
        ("GEOMETRY", "MariaDBGeometryType"),
        ("POINT", "MariaDBPointType"),
        ("LINESTRING", "MariaDBLineStringType"),
        ("POLYGON", "MariaDBPolygonType"),
        ("MULTIPOINT", "MariaDBMultiPointType"),
        ("MULTILINESTRING", "MariaDBMultiLineStringType"),
        ("MULTIPOLYGON", "MariaDBMultiPolygonType"),
        ("GEOMETRYCOLLECTION", "MariaDBGeometryCollectionType"),
    )

    @pytest.fixture
    def dialect(self):
        return MariaDBDialect(version=(10, 6, 0))

    @pytest.mark.parametrize("word,cls_name", SPATIAL)
    def test_formatter_renders_ref_system_id(self, dialect, word, cls_name):
        cls = getattr(maria_types, cls_name)
        rendered, params = dialect.format_data_type(cls(dialect, 4326))
        assert rendered == f"{word} REF_SYSTEM_ID=4326"
        assert params == ()

    @pytest.mark.parametrize("word,cls_name", SPATIAL)
    def test_parse_reads_ref_system_id(self, dialect, word, cls_name):
        # The spaces around '=' are tolerated by the server and by the reader.
        parsed = MariaDBTypeParser(dialect).parse(f"{word.lower()} ref_system_id = 4326")
        assert type(parsed).__name__ == cls_name
        assert parsed.srid == 4326

    @pytest.mark.parametrize("word,cls_name", SPATIAL)
    def test_the_rendered_attribute_round_trips(self, dialect, word, cls_name):
        cls = getattr(maria_types, cls_name)
        declared = cls(dialect, 4326)
        rendered, _ = dialect.format_data_type(declared)
        assert MariaDBTypeParser(dialect).parse(rendered) == declared

    def test_no_srid_renders_the_bare_word(self, dialect):
        for word, cls_name in self.SPATIAL:
            cls = getattr(maria_types, cls_name)
            assert dialect.format_data_type(cls(dialect))[0] == word

    def test_the_mysql_srid_spelling_is_not_read(self, dialect):
        """``SRID <n>`` arrives from nowhere MariaDB writes.

        Every measured server rejects it (errno 1064), so it cannot come out of
        a MariaDB catalog, and it is deliberately not one of the spellings
        ``the introspection parser`` reads: the type parses as the bare spatial word with no
        declared reference system rather than acquiring one from invalid DDL.
        """
        assert MariaDBTypeParser(dialect).parse("point srid 4326").srid is None


class TestSpatialLiteralFormatting:
    """Test spatial literal formatting."""

    def test_format_spatial_literal(self):
        """Test spatial literal formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = dialect._format_spatial_literal_parts("POINT(1 1)")
        assert "ST_GeomFromText" in sql
        assert params == ("POINT(1 1)",)

    def test_format_spatial_literal_with_srid(self):
        """Test spatial literal formatting with SRID."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = dialect._format_spatial_literal_parts("POINT(1 1)", srid=4326)
        assert "ST_GeomFromText" in sql
        assert 4326 in params


class TestSpatialFunctionFormatting:
    """Test spatial function formatting."""

    def test_format_st_geom_from_text(self):
        """Test ST_GeomFromText formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        expr = MariaDBSTGeomFromTextExpression(dialect, "POINT(1 1)")
        sql, params = expr.to_sql()
        assert "ST_GeomFromText" in sql
        assert params == ("POINT(1 1)",)

    def test_format_st_as_text(self):
        """ST_AsText is an expression node, not a dialect fragment."""
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.impl.mariadb.functions.spatial import (
            st_as_text,
        )

        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = st_as_text(dialect, Column(dialect, "geom_col")).to_sql()
        assert "ST_ASTEXT" in sql
        assert "geom_col" in sql
        assert params == ()

    def test_format_st_as_geojson(self):
        """ST_AsGeoJSON is an expression node, not a dialect fragment."""
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.impl.mariadb.functions.spatial import (
            st_as_geojson,
        )

        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = st_as_geojson(dialect, Column(dialect, "geom_col")).to_sql()
        assert "ST_ASGEOJSON" in sql
        assert "geom_col" in sql
        assert params == ()

    def test_format_st_distance(self):
        """Test ST_Distance formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        expr = MariaDBSTDistanceExpression(dialect, "geom1", "geom2")
        sql, params = expr.to_sql()
        assert "ST_Distance" in sql

    def test_format_st_within(self):
        """Test ST_Within formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        expr = MariaDBSTWithinExpression(dialect, "geom1", "geom2")
        sql, params = expr.to_sql()
        assert "ST_Within" in sql

    def test_format_st_contains(self):
        """Test ST_Contains formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        expr = MariaDBSTContainsExpression(dialect, "geom1", "geom2")
        sql, params = expr.to_sql()
        assert "ST_Contains" in sql

    def test_format_st_distance_sphere(self):
        """Test ST_Distance_Sphere formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = dialect._format_st_distance_sphere_parts("geom1", "geom2")
        assert "ST_Distance_Sphere" in sql

    def test_format_st_intersects(self):
        """Test ST_Intersects formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = dialect._format_st_intersects_parts("geom1", "geom2")
        assert "ST_Intersects" in sql


class TestSpatialIndexFormatting:
    """Test SPATIAL index creation formatting."""

    def test_format_create_spatial_index(self):
        """Test CREATE SPATIAL INDEX formatting."""
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = dialect._format_create_spatial_index_parts("idx_spatial", "test_table", "geom_col")
        assert "SPATIAL INDEX" in sql
        assert "idx_spatial" in sql
        assert "test_table" in sql
        assert "geom_col" in sql

    def test_format_create_spatial_index_unsupported(self):
        """Test CREATE SPATIAL INDEX raises error for unsupported version."""
        # MariaDB always supports spatial index, so this should not raise
        dialect = MariaDBDialect(version=(10, 3, 0))
        sql, params = dialect._format_create_spatial_index_parts("idx_spatial", "test_table", "geom_col")
        assert "SPATIAL INDEX" in sql
