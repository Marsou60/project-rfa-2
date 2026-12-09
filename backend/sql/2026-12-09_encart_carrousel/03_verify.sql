-- Lecture seule.
SELECT column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'app_announcement' AND column_name = 'position';

SELECT indexname FROM pg_indexes
WHERE schemaname = 'public' AND tablename = 'app_announcement';

SELECT id, title, position, is_active, audience FROM public.app_announcement ORDER BY position, created_at, id;
