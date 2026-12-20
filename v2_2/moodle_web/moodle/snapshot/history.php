<?php
/** Actual persisted observations. Historical payloads are never rewritten. */
function ns_log_key($row) {
    $fields = ['eventname', 'objectid', 'contextid', 'userid', 'courseid', 'relateduserid', 'timecreated'];
    return implode("\0", array_map(fn($field) => (string)($row[$field] ?? ''), $fields));
}
function ns_history(&$out) {
    global $DB;
    $logs = ns_table('logstore_standard_log');
    $logindex = [];
    foreach ($logs as $log) $logindex[ns_log_key((array)$log)][] = $log;
    $out['events'] = [];
    $out['native_max_sequence'] = 0;
    if ($DB->get_manager()->table_exists('local_courseaudit_event')) {
        foreach (ns_table('local_courseaudit_event') as $row) {
            $out['native_max_sequence'] = (int)$row->id;
            $out['events'][] = ['native_sequence' => (int)$row->id, 'event_uuid' => $row->eventuuid,
                'payload' => $row->payload ? json_decode($row->payload, true, 512, JSON_THROW_ON_ERROR) : null,
                'native_callback_status' => $row->callbackstatus,
                'native_callback_response' => $row->callbackreply ? json_decode($row->callbackreply, true) : null];
        }
    }
    $names = [
        '\\mod_assign\\event\\user_override_created', '\\mod_assign\\event\\user_override_updated',
        '\\mod_assign\\event\\user_override_deleted', '\\mod_assign\\event\\group_override_created',
        '\\mod_assign\\event\\group_override_updated', '\\mod_assign\\event\\group_override_deleted',
        '\\mod_assign\\event\\extension_granted', '\\core\\event\\group_member_added',
        '\\core\\event\\group_member_removed', '\\core\\event\\group_deleted',
        '\\core\\event\\course_module_created', '\\core\\event\\course_module_updated',
        '\\core\\event\\course_module_deleted',
    ];
    $deadline = array_filter($logs, fn($log) => in_array($log->eventname, $names, true));
    $matches = [];
    foreach ($out['events'] as $event) {
        $data = $event['payload']['native_event_data'] ?? [];
        foreach ($logindex[ns_log_key($data)] ?? [] as $log) {
            if (!isset($deadline[$log->id]) || ($data['other'] ?? []) != json_decode($log->other ?: '{}', true)) continue;
            $matches[] = ['log_id' => (int)$log->id, 'native_sequence' => $event['native_sequence'],
                'event_uuid' => $event['event_uuid'], 'eventname' => $log->eventname,
                'courseid' => (int)$log->courseid, 'objectid' => $log->objectid,
                'relateduserid' => $log->relateduserid, 'timecreated' => (int)$log->timecreated];
        }
    }
    $out['deadline_audit'] = ['schema' => 'westbridge.native-deadline-audit.v2',
        'native_log_rows' => array_map(fn($row) => (array)$row, array_values($deadline)),
        'observer_event_log_ids' => array_values(array_unique(array_column($matches, 'log_id'))),
        'observer_matches' => $matches, 'latest_log_id' => $logs ? (int)max(array_keys($logs)) : 0];
    $grade = ['source_id' => 'moodle-native-grade-observer-v6',
        'installed_version' => get_config('local_teachingaudit', 'version') ?: null,
        'latest_sequence' => 0, 'events' => [], 'pending_postcommit_sequences' => [],
        'callback_enabled' => (bool)get_config('local_teachingaudit', 'callback_enabled')];
    if ($grade['installed_version']) {
        foreach (ns_table('local_teachingaudit_event') as $row) {
            $grade['latest_sequence'] = (int)$row->id;
            if (!$row->payload) {
                $grade['pending_postcommit_sequences'][] = (int)$row->id;
                continue;
            }
            $event = json_decode($row->payload, true, 512, JSON_THROW_ON_ERROR);
            $event['native_callback_status'] = $row->callbackstatus;
            $event['native_callback_response'] = $row->callbackreply ? json_decode($row->callbackreply, true) : null;
            $event['native_log_matching_ids'] = [];
            $source = westbridge_grade_log_source($event);
            if ($source !== null) {
                foreach ($logindex[ns_log_key($source)] ?? [] as $log) {
                    if (westbridge_grade_log_matches($event, $log)) $event['native_log_matching_ids'][] = (int)$log->id;
                }
            }
            $grade['events'][] = $event;
        }
    }
    $grade['visibility_observations'] = \local_teachingaudit\visibility_observer::export_all();
    $out['grade_history'] = $grade;
    $out['v9_delivery_receipts'] = [];
    if ($DB->get_manager()->table_exists('local_v9_delivery')) {
        foreach (ns_table('local_v9_delivery') as $row) $out['v9_delivery_receipts'][] = [
            'deliverykey' => $row->deliverykey, 'payloadsha' => $row->payloadsha,
            'messageid' => (int)$row->messageid, 'discussionid' => (int)$row->discussionid,
            'receipt' => json_decode($row->receipt, true, 512, JSON_THROW_ON_ERROR)];
    }
}
/** Pure metadata matching. The observer's audit-module context is not the event context. */
function westbridge_grade_log_source(array $event): ?array {
    $data=$event['native_event_data']??null;
    if(!is_array($data))return null;
    foreach(['eventname','objectid','contextid','userid','courseid','relateduserid','timecreated']as$field){
        if(!array_key_exists($field,$data)||(!is_string($data[$field])&&!is_int($data[$field])&&$data[$field]!==null))return null;
    }
    if(!is_string($data['eventname'])||$data['eventname']===''||!array_key_exists('other',$data)||(!is_array($data['other'])&&$data['other']!==null))return null;
    return $data;
}
function westbridge_grade_log_matches(array $event, object $log): bool {
    $data=westbridge_grade_log_source($event);
    if($data===null)return false;
    foreach(['eventname','objectid','contextid','userid','courseid','relateduserid','timecreated']as$field){
        if(!property_exists($log,$field)||(!is_string($log->$field)&&!is_int($log->$field)&&$log->$field!==null)||(string)$data[$field]!== (string)$log->$field)return false;
    }
    if(!property_exists($log,'other')||!is_string($log->other))return false;
    try{$other=json_decode($log->other,true,512,JSON_THROW_ON_ERROR);}catch(\JsonException $e){return false;}
    return $other===null ? $data['other']===null : is_array($other)&&is_array($data['other'])&&$data['other']==$other;
}
