-- The loader must never load the same file content twice (resent files are skipped).
-- Returns any file hash that appears more than once in the load audit.
select file_hash, count(*) as times_loaded, listagg(file_name, ', ') as file_names
from {{ source('ingestion', 'load_audit') }}
group by file_hash
having count(*) > 1
