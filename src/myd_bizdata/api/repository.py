"""PostgreSQL read repository for the dashboard API."""
from __future__ import annotations
import os
from typing import Any
from uuid import UUID
import psycopg
from psycopg.rows import dict_row

from myd_bizdata.core.normalization import normalize_phone, normalize_text

class DatabaseNotConfigured(RuntimeError):
    """Raised when DATABASE_URL is absent."""

class PostgresBusinessRepository:
    """Request-scoped PostgreSQL repository; domain models remain ORM-free."""
    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn or os.getenv("DATABASE_URL", "")

    def _connect(self):
        if not self.dsn:
            raise DatabaseNotConfigured("متغیر DATABASE_URL تنظیم نشده است")
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)

    @staticmethod
    def _where(*, q=None, category=None, city=None, region=None, country_code=None,
               active=None, south=None, west=None, north=None, east=None):
        clauses: list[str] = []
        params: list[Any] = []
        normalized_q = normalize_text(q)
        if normalized_q:
            clauses.append("(name ILIKE %s OR COALESCE(category,'') ILIKE %s "
                           "OR COALESCE(city,'') ILIKE %s OR COALESCE(address,'') ILIKE %s "
                           "OR COALESCE(phone,'') LIKE %s)")
            phone_query = normalize_phone(q) or normalized_q
            params.extend([f"%{normalized_q}%"] * 4 + [f"%{phone_query}%"])
        for column, value in (("category", category), ("city", city),
                              ("region", region), ("country_code", country_code)):
            if value and value.strip():
                clauses.append(f"lower({column}) = lower(%s)")
                params.append(value.strip())
        if active is not None:
            clauses.append("is_active = %s")
            params.append(active)
        bbox = (south, west, north, east)
        if any(value is not None for value in bbox):
            if any(value is None for value in bbox):
                raise ValueError("برای فیلتر نقشه هر چهار ضلع محدوده الزامی است")
            clauses.extend(["latitude BETWEEN %s AND %s", "longitude BETWEEN %s AND %s"])
            params.extend([south, north, west, east])
        return (" WHERE " + " AND ".join(clauses) if clauses else ""), params

    def search(self, *, q=None, category=None, city=None, region=None, country_code=None,
               active=None, south=None, west=None, north=None, east=None,
               limit=25, offset=0, sort="name"):
        where, params = self._where(q=q, category=category, city=city, region=region,
            country_code=country_code, active=active, south=south, west=west,
            north=north, east=east)
        order_by = {"name":"lower(name) ASC", "recent":"last_seen_at DESC",
                    "city":"lower(COALESCE(city,'')) ASC, lower(name) ASC"}[sort]
        with self._connect() as conn:
            total = conn.execute("SELECT count(*) AS total FROM businesses"+where, params).fetchone()["total"]
            rows = conn.execute(
                "SELECT business_id,name,category,phone,website,address,city,region,country_code,"
                "latitude,longitude,is_active,last_seen_at FROM businesses"+where+
                f" ORDER BY {order_by} LIMIT %s OFFSET %s", [*params,limit,offset]).fetchall()
        return [dict(row) for row in rows], int(total)

    def get(self, business_id: UUID):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM businesses WHERE business_id=%s",[business_id]).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["sources"] = [dict(x) for x in conn.execute(
                "SELECT source_id,source_record_id,source_url,observed_at,raw_payload_hash "
                "FROM business_sources WHERE business_id=%s ORDER BY observed_at DESC",
                [business_id]).fetchall()]
            result["provenance"] = [dict(x) for x in conn.execute(
                "SELECT field_name,source_id,source_record_id,source_url,observed_at,confidence,license_id "
                "FROM business_field_provenance WHERE business_id=%s "
                "ORDER BY field_name,observed_at DESC",[business_id]).fetchall()]
            result["history"] = [dict(x) for x in conn.execute(
                "SELECT field_name,old_value,new_value,source_id,source_record_id,observed_at,changed_at "
                "FROM business_change_history WHERE business_id=%s "
                "ORDER BY changed_at DESC LIMIT 100",[business_id]).fetchall()]
            return result

    def facets(self):
        with self._connect() as conn:
            cats=conn.execute("SELECT DISTINCT category FROM businesses WHERE category IS NOT NULL "
                "AND trim(category)<>'' ORDER BY category LIMIT 500").fetchall()
            cities=conn.execute("SELECT DISTINCT city FROM businesses WHERE city IS NOT NULL "
                "AND trim(city)<>'' ORDER BY city LIMIT 500").fetchall()
            regions=conn.execute("SELECT DISTINCT region FROM businesses WHERE region IS NOT NULL "
                "AND trim(region)<>'' ORDER BY region LIMIT 500").fetchall()
        return {"categories":[x["category"] for x in cats],"cities":[x["city"] for x in cities],
                "regions":[x["region"] for x in regions]}

    def stats(self):
        with self._connect() as conn:
            row=conn.execute("SELECT count(*) AS total, count(*) FILTER (WHERE latitude IS NOT NULL) "
                "AS geocoded, count(DISTINCT category) FILTER (WHERE category IS NOT NULL) AS categories, "
                "count(DISTINCT city) FILTER (WHERE city IS NOT NULL) AS cities FROM businesses").fetchone()
        return {key:int(value or 0) for key,value in row.items()}
