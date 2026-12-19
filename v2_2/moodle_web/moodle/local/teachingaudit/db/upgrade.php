<?php
defined('MOODLE_INTERNAL') || die();

/** Explicit future V9 deployment only. Never invoked automatically by observer. */
function xmldb_local_teachingaudit_upgrade($oldversion) {
    global $DB;
    if ($oldversion < 2026110100) {
        $table = new xmldb_table('local_v9_visibility');
        if (!$DB->get_manager()->table_exists($table)) {
            $table->add_field('id', XMLDB_TYPE_INTEGER, '10', null, XMLDB_NOTNULL, XMLDB_SEQUENCE);
            $table->add_field('observationkey', XMLDB_TYPE_CHAR, '200', null, XMLDB_NOTNULL);
            $table->add_field('payload', XMLDB_TYPE_TEXT, null, null, XMLDB_NOTNULL);
            $table->add_field('payloadsha', XMLDB_TYPE_CHAR, '64', null, XMLDB_NOTNULL);
            $table->add_key('primary', XMLDB_KEY_PRIMARY, ['id']);
            $table->add_index('observationkey', XMLDB_INDEX_UNIQUE, ['observationkey']);
            $DB->get_manager()->create_table($table);
        }
        upgrade_plugin_savepoint(true, 2026110100, 'local', 'teachingaudit');
    }
    return true;
}
