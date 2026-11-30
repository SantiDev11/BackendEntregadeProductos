-- Migración 012: la tabla empresas también guarda quién la creó y quién hizo el último cambio, como las demás tablas.
--
--   Get-Content migraciones\012_auditoria_empresas.sql | mysql -u root entrega_productos
--
-- Las empresas que ya existen quedan con NULL (no se sabe quién las creó). En el registro público, creado_por es el id
-- del usuario de la propia empresa. Solo agrega dos columnas: no cambia ningún dato.

ALTER TABLE empresas
    ADD COLUMN creado_por INT NULL,
    ADD COLUMN actualizado_por INT NULL;
