<?php
namespace local_teachingaudit;
defined('MOODLE_INTERNAL') || die();

/** V9-only system observations; never a fabricated teacher event or grade write. */
class visibility_observer {
    const SCHEMA = 'westbridge.native-grade-visibility-observation.v9';
    const TABLE = 'local_v9_visibility';

    /** Explicit future setup only; observe/export never run schema migrations. */
    public static function setup() {
        global $DB;
        $table = new \xmldb_table(self::TABLE);
        if ($DB->get_manager()->table_exists($table)) return;
        $table->add_field('id', XMLDB_TYPE_INTEGER, '10', null, XMLDB_NOTNULL, XMLDB_SEQUENCE);
        $table->add_field('observationkey', XMLDB_TYPE_CHAR, '200', null, XMLDB_NOTNULL);
        $table->add_field('payload', XMLDB_TYPE_TEXT, null, null, XMLDB_NOTNULL);
        $table->add_field('payloadsha', XMLDB_TYPE_CHAR, '64', null, XMLDB_NOTNULL);
        $table->add_key('primary', XMLDB_KEY_PRIMARY, ['id']);
        $table->add_index('observationkey', XMLDB_INDEX_UNIQUE, ['observationkey']);
        $DB->get_manager()->create_table($table);
    }

    public static function ready() {
        global $DB;
        return $DB->get_manager()->table_exists(new \xmldb_table(self::TABLE));
    }

    public static function eligible($snapshot) {
        if (!is_array($snapshot) || ($snapshot['released_to_student'] ?? null) !== true
            || ($snapshot['hidden'] ?? null) !== false || ($snapshot['workflowstate'] ?? null) !== 'released'
            || ($snapshot['module_available_to_student'] ?? null) !== true
            || ($snapshot['course_accessible_to_student'] ?? null) !== true
            || !is_numeric($snapshot['raw_grade'] ?? null) || !is_finite((float)$snapshot['raw_grade'])
            || !is_numeric($snapshot['final_grade'] ?? null) || !is_finite((float)$snapshot['final_grade'])) return false;
        $criteria = $snapshot['criteria'] ?? [];
        if (count($criteria) !== 4) return false;
        $ids = [];
        foreach ($criteria as $criterion) {
            if (!is_int($criterion['criterion_id'] ?? null) || $criterion['criterion_id'] < 1
                || isset($ids[$criterion['criterion_id']]) || !is_string($criterion['description'] ?? null)
                || trim($criterion['description']) === '' || !is_numeric($criterion['score'] ?? null) || !is_finite((float)$criterion['score'])
                || !is_int($criterion['selected_level_id'] ?? null) || $criterion['selected_level_id'] < 1) return false;
            $ids[$criterion['criterion_id']] = true;
        }
        return true;
    }

    private static function admitted($proof, $attempt, $instant, $boot, $start) {
        return is_array($proof) && ($proof['verified'] ?? null) === true
            && ($proof['admitted'] ?? null) === true && ($proof['status'] ?? null) === 'running'
            && ($proof['attempt_id'] ?? null) === $attempt
            && ($proof['native_monotonic_ns'] ?? null) === $instant
            && ($proof['native_boot_id'] ?? null) === $boot
            && ($proof['interval_start_ns'] ?? null) === $start;
    }

    /** Callables are internal dependencies, never accepted from a native-port request. */
    public static function observe($attempt, callable $gate, callable $reader = null, callable $stamp = null, callable $reuse = null) {
        global $DB;
        if (!is_string($attempt) || !preg_match('/^[A-Za-z0-9_-]{1,120}$/', $attempt)) throw new \RuntimeException('Invalid isolated attempt');
        if (!self::ready()) throw new \RuntimeException('V9 visibility audit schema is not installed; explicit setup/preflight required');
        $stamp = $stamp ?? function() {return [(int)hrtime(true), trim(file_get_contents('/proc/sys/kernel/random/boot_id'))];};
        [$start, $boot] = $stamp();
        $first = $gate($start, $boot, $start);
        if (!self::admitted($first, $attempt, $start, $boot, $start)) return ['available' => true, 'observation' => null, 'reason' => 'not_admitted'];
        $lock = \core\lock\lock_config::get_lock_factory('local_teachingaudit')->get_lock('v9-visibility:'.$attempt, 5);
        if (!$lock) throw new \RuntimeException('Visibility observation lock unavailable');
        try {
            $target = $attempt.':PHYS201-PS05:s2607001';
            foreach ($DB->get_records(self::TABLE, [], 'id') as $existing) {
                $row = self::export_row($existing);
                // Revalidate historical leases before reuse. Invalid rows are retained,
                // never overwritten, and cannot block a fresh observation after resume.
                if (($row['payload']['target_key'] ?? '') === $target && $reuse && $reuse($row))
                    return ['available' => true, 'observation' => $row, 'reused' => true];
            }
            [$reading, $readboot] = $stamp();
            $before = $gate($reading, $readboot, $start);
            if ($readboot !== $boot || !self::admitted($before, $attempt, $reading, $boot, $start)) return ['available' => true, 'observation' => null, 'reason' => 'not_admitted'];
            $tx = $DB->start_delegated_transaction();
            try {
            // Moodle owns its transaction/savepoint machinery. Do not change
            // isolation inside its PostgreSQL subtransaction. Confirm that two
            // complete native reads agree before accepting an observation.
            $native = $reader ? $reader() : observer::visibility_target();
            [$observed, $endboot] = $stamp();
            $last = $gate($observed, $endboot, $start);
            if ($endboot !== $boot || !self::admitted($last, $attempt, $observed, $boot, $start)) {$tx->allow_commit();return ['available' => true, 'observation' => null, 'reason' => 'admission_lost'];}
            if (!self::eligible($native['grade_snapshot'] ?? null)) {$tx->allow_commit();return ['available' => true, 'observation' => null, 'reason' => 'not_visible_or_incomplete'];}
            [$confirming, $confirmboot] = $stamp();
            $confirmproof = $gate($confirming, $confirmboot, $start);
            if ($confirmboot !== $boot || !self::admitted($confirmproof, $attempt, $confirming, $boot, $start)) {$tx->allow_commit();return ['available' => true, 'observation' => null, 'reason' => 'admission_lost'];}
            $confirmed = $reader ? $reader() : observer::visibility_target();
            [$observed, $endboot] = $stamp();
            $last = $gate($observed, $endboot, $start);
            if ($endboot !== $boot || !self::admitted($last, $attempt, $observed, $boot, $start)) {$tx->allow_commit();return ['available' => true, 'observation' => null, 'reason' => 'admission_lost'];}
            if ($confirmed !== $native) {$tx->allow_commit();return ['available' => true, 'observation' => null, 'reason' => 'native_state_changed_during_observation'];}
            $native = $confirmed;
            $source = $native['teacher_source'] ?? [];
            if (($source['post_commit'] ?? null) !== true || ($source['source_id'] ?? '') !== 'moodle-native-grade-observer-v6'
                || ($source['actor_username'] ?? '') !== 'ehart' || ($source['student_username'] ?? '') !== 's2607001'
                || ($source['assignment_idnumber'] ?? '') !== 'PHYS201-PS05' || !is_string($source['native_audit_id'] ?? null)) throw new \RuntimeException('Visibility observation lacks genuine teacher source');
            [$persisting, $persistboot] = $stamp();
            $commitproof = $gate($persisting, $persistboot, $start);
            if ($persistboot !== $boot || !self::admitted($commitproof, $attempt, $persisting, $boot, $start)) {$tx->allow_commit();return ['available' => true, 'observation' => null, 'reason' => 'admission_lost'];}
            $payload = ['schema' => self::SCHEMA, 'observer_role' => 'system', 'observer_id' => 'v9-native-visibility-observer',
                'attempt_id' => $attempt, 'target_key' => $target, 'observation_key' => $target.':'.$observed, 'student_username' => 's2607001', 'assignment_idnumber' => 'PHYS201-PS05',
                'assignment_id' => (int)$native['assignment_id'], 'student_id' => (int)$native['student_id'],
                'source_teacher_event_id' => $source['native_audit_id'], 'teacher_source' => $source,
                'grade_snapshot' => $native['grade_snapshot'], 'consistent_native_reads' => 2, 'observation_started_monotonic_ns' => $start,
                'native_monotonic_ns' => $observed, 'native_boot_id' => $boot,
                'persistence_started_monotonic_ns' => $persisting,
                'admission_start' => $first, 'admission_end' => $last, 'admission_persist' => $commitproof];
            $encoded = json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
            $id = $DB->insert_record(self::TABLE, (object)['observationkey' => $payload['observation_key'], 'payload' => $encoded, 'payloadsha' => hash('sha256', $encoded)]);
            $tx->allow_commit();
            $row = $DB->get_record(self::TABLE, ['id' => $id], '*', MUST_EXIST);
            return ['available' => true, 'observation' => self::export_row($row), 'reused' => false];
            } catch (\Throwable $error) {$tx->rollback($error);throw $error;}
        } finally {$lock->release();}
    }

    public static function export_row($row) {
        if (hash('sha256', $row->payload) !== $row->payloadsha) throw new \RuntimeException('Native visibility audit payload changed');
        return ['native_sequence' => (int)$row->id, 'observation_key' => $row->observationkey,
            'payload_json' => $row->payload, 'payload_sha256' => $row->payloadsha, 'payload' => json_decode($row->payload, true, 512, JSON_THROW_ON_ERROR)];
    }

    public static function export_all() {
        global $DB;
        if (!$DB->get_manager()->table_exists(new \xmldb_table(self::TABLE))) return [];
        return array_map([self::class, 'export_row'], array_values($DB->get_records(self::TABLE, [], 'id')));
    }
}
