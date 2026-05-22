-- Reset Home Manager Agent inventory storage.
-- This deletes all inventory rows and removes the table.
-- The Home Assistant integration will recreate the table on next startup.

USE inventory_db;
DROP TABLE IF EXISTS inventory_items;
