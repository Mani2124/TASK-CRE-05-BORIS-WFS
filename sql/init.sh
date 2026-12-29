#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=loader_password="$IRIS_PASSWORD" <<'SQL'
CREATE EXTENSION IF NOT EXISTS postgis;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE TEMP ON DATABASE iris FROM PUBLIC;
CREATE ROLE iris_loader LOGIN PASSWORD :'loader_password';
CREATE SCHEMA iris_staging;
GRANT USAGE ON SCHEMA iris_staging TO iris_loader;
CREATE TABLE iris_staging.boris_zones (
 source_key text NOT NULL,
 source_label text NOT NULL,
 source_url text NOT NULL,
 source_layer text NOT NULL,
 source_id text NOT NULL,
 reference_date text NOT NULL DEFAULT '',
 zone_name text,
 land_value_eur_m2 numeric,
 source_properties jsonb NOT NULL,
 geom geometry(MultiPolygon,25832) NOT NULL,
 area_m2 double precision NOT NULL,
 content_hash text NOT NULL,
 ingested_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(source_key,source_id,reference_date),
 CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
 CHECK (area_m2 > 0),
 CHECK (land_value_eur_m2 IS NULL OR land_value_eur_m2 >= 0)
);
CREATE INDEX boris_geometry_idx ON iris_staging.boris_zones USING gist(geom);
GRANT SELECT, INSERT, UPDATE ON iris_staging.boris_zones TO iris_loader;
SQL
