-- Record which OS process owns a job so a restart only fails jobs whose owner is gone.
-- NULL = job created before this migration (owner unknown).
ALTER TABLE jobs ADD COLUMN owner_pid INTEGER;
