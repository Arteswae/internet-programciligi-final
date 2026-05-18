CREATE TABLE IF NOT EXISTS dynamic_records (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    record_type VARCHAR(50) NOT NULL,
    data JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS system_logs (
    id SERIAL PRIMARY KEY,
    log_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    action_type VARCHAR(100),
    details JSONB
);

CREATE OR REPLACE FUNCTION log_new_record()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO system_logs (action_type, details)
    VALUES ('CREATE', json_build_object('table', TG_TABLE_NAME, 'record_id', NEW.id, 'record_type', NEW.record_type));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER after_record_insert
AFTER INSERT ON dynamic_records
FOR EACH ROW
EXECUTE FUNCTION log_new_record();

CREATE OR REPLACE PROCEDURE update_group_permissions(
    p_group_name VARCHAR,
    p_can_create BOOLEAN,
    p_can_read BOOLEAN,
    p_can_update BOOLEAN,
    p_can_delete BOOLEAN
)
AS $$
BEGIN
    INSERT INTO dynamic_records (record_type, data)
    VALUES (
        'permission_matrix',
        json_build_object(
            'group_name', p_group_name,
            'crud_rights', json_build_object(
                'create', p_can_create,
                'read', p_can_read,
                'update', p_can_update,
                'delete', p_can_delete
            )
        )
    );
END;
$$ LANGUAGE plpgsql;

INSERT INTO dynamic_records (record_type, data) 
VALUES ('supervisor', '{"username": "admin", "password": "123", "role": "supervisor"}');