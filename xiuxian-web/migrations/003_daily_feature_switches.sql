INSERT IGNORE INTO bot_setting_values (setting_id, field_name, field_value, is_secret)
SELECT settings.id, 'task_realm_enabled',
       CASE WHEN realm.field_name IS NULL OR realm.field_value IN ('秘境', '秘域')
            THEN 'True' ELSE 'False' END, 0
FROM bot_settings AS settings
LEFT JOIN bot_setting_values AS realm
  ON realm.setting_id = settings.id AND realm.field_name = 'realm_type';

INSERT IGNORE INTO bot_setting_values (setting_id, field_name, field_value, is_secret)
SELECT settings.id, 'task_beichuangong_enabled',
       CASE WHEN COALESCE(master.field_value, '') REGEXP '^[0-9]+$'
                 AND master.field_value <> '0' THEN 'True' ELSE 'False' END, 0
FROM bot_settings AS settings
LEFT JOIN bot_setting_values AS master
  ON master.setting_id = settings.id AND master.field_name = 'master_qq';
