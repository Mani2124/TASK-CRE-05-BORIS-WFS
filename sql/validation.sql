-- Run SELECT queries through the app role or in psql.
SELECT version(), PostGIS_Full_Version();
SELECT source_label, source_url, source_layer, reference_date,
       count(*) AS polygons, count(DISTINCT source_id) AS unique_source_ids
FROM iris_staging.boris_zones
GROUP BY source_label, source_url, source_layer, reference_date
ORDER BY 1,4;

SELECT count(*) AS rows,
       count(*) FILTER(WHERE NOT ST_IsValid(geom)) AS invalid,
       count(*) FILTER(WHERE ST_IsEmpty(geom)) AS empty,
       count(*) FILTER(WHERE ST_SRID(geom)<>25832) AS wrong_srid,
       count(*) FILTER(WHERE abs(area_m2-ST_Area(geom))>0.01) AS area_mismatches
FROM iris_staging.boris_zones;

-- Expected zero rows; the primary key also enforces this.
SELECT source_key,source_id,reference_date,count(*)
FROM iris_staging.boris_zones
GROUP BY 1,2,3 HAVING count(*)>1;

-- Inspect permissions for the restricted application role.
SELECT has_schema_privilege('iris_loader','public','CREATE') AS can_create_public,
       has_schema_privilege('iris_loader','iris_staging','CREATE') AS can_create_staging,
       has_table_privilege('iris_loader','iris_staging.boris_zones','INSERT') AS can_insert_staging,
       has_table_privilege('iris_loader','iris_staging.boris_zones','DELETE') AS can_delete_staging;

SELECT source_id,zone_name,reference_date,land_value_eur_m2,
       round(area_m2::numeric,2) AS area_m2,ST_SRID(geom),ST_IsValid(geom)
FROM iris_staging.boris_zones LIMIT 10;
