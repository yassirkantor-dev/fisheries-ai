DO $$
DECLARE
    r RECORD;
    v_count BIGINT;
BEGIN
    RAISE NOTICE 'SCHEMA | TABLE | ACTUAL_ROWS';

    FOR r IN
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_type = 'BASE TABLE'
          AND table_schema IN (
              'agent_core',
              'kapal',
              'nelayan',
              'pelabuhan',
              'regulasi',
              'statintel',
              'reporting'
          )
        ORDER BY table_schema, table_name
    LOOP
        EXECUTE format(
            'SELECT COUNT(*) FROM %I.%I',
            r.table_schema,
            r.table_name
        ) INTO v_count;

        RAISE NOTICE '% | % | %',
            r.table_schema,
            r.table_name,
            v_count;
    END LOOP;
END $$;