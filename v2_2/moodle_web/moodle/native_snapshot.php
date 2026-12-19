<?php
/** Private native-state CLI. This file is not installed under Moodle's web root. */
define('CLI_SCRIPT', true);
$options = getopt('', ['config:']);
$config = realpath($options['config'] ?? '');
if (!$config || $config !== realpath(getenv('TEACHING_MOODLE_CONFIG') ?: '')) {
    throw new RuntimeException('Explicit own-profile Moodle configuration required');
}
require($config);
if ($CFG->dbname !== getenv('TEACHER_DATABASE')) {
    throw new RuntimeException('Wrong native Moodle database');
}
$request = json_decode(stream_get_contents(STDIN), true, 128, JSON_THROW_ON_ERROR);
$scope = $request['scope'] ?? 'all';
if (!in_array($scope, ['all', 'guard'], true)) {
    throw new InvalidArgumentException('Unknown native snapshot scope');
}
require_once($CFG->dirroot . '/mod/assign/locallib.php');
require_once($CFG->dirroot . '/mod/forum/lib.php');
require_once($CFG->libdir . '/gradelib.php');
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->dirroot . '/local/courseaudit/classes/deadlines.php');
require_once($CFG->dirroot . '/local/teachingaudit/classes/visibility_observer.php');
require(__DIR__ . '/snapshot/current.php');
require(__DIR__ . '/snapshot/history.php');
require(__DIR__ . '/snapshot/access.php');

$DB->execute('SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY');
$transaction = $DB->start_delegated_transaction();
$all = $scope === 'all';
$out = [
    'schema' => 'westbridge.moodle-state.v1', 'scope' => $scope,
    'database' => $CFG->dbname,
    'runtime' => [
        'config' => $config, 'wwwroot' => $CFG->wwwroot, 'database' => $CFG->dbname,
        'php_time' => time(), 'php_time_iso' => gmdate('c'),
        'real_monotonic_ns' => (int)hrtime(true),
        'timezone' => date_default_timezone_get(), 'reverse_proxy' => (bool)($CFG->reverseproxy ?? false),
    ],
    'accounts' => ns_accounts(), 'courses' => [], 'resources' => [],
    'groups' => [], 'forums' => [], 'posts' => [],
];
$users = [];
foreach (ns_table('user') as $user) {
    if (isset($out['accounts'][$user->username])) $users[$user->id] = $user;
}
$teacher = ns_find('user', ['username' => 'ehart']);
if (!$teacher) throw new RuntimeException('Native teacher account missing');
$modules = ns_table('modules');
$sections = ns_table('course_sections');
$cms = ns_group(ns_table('course_modules'), 'course');
$groupmembers = ns_group(ns_table('groups_members'), 'groupid');
$coursegroups = ns_group(ns_table('groups'), 'courseid');
$enrolments = ns_group(ns_table('user_enrolments'), 'enrolid');
$enrolmethods = ns_group(ns_table('enrol'), 'courseid');
$roleassignments = ns_group(ns_table('role_assignments'), 'contextid');
$roles = ns_table('role');
$course_objects = [];
$module_objects = [];
if ($all) {
    $out['assignments'] = [];
    $out['private_rubric_policy'] = ns_rubric_policy();
}
foreach (ns_table('course') as $course) {
    if ((int)$course->id === (int)SITEID) continue;
    $short = $course->shortname;
    $course_objects[$short] = $course;
    $context = context_course::instance($course->id);
    $enrolled = [];
    $active = [];
    foreach ($enrolmethods[$course->id] ?? [] as $method) {
        foreach ($enrolments[$method->id] ?? [] as $entry) {
            if (!isset($users[$entry->userid])) continue;
            $user = $users[$entry->userid];
            $userroles = [];
            foreach ($roleassignments[$context->id] ?? [] as $role) {
                if ($role->userid == $user->id) $userroles[(int)$role->roleid] = $roles[$role->roleid]->shortname;
            }
            ksort($userroles);
            $membergroups = [];
            foreach ($coursegroups[$course->id] ?? [] as $group) {
                foreach ($groupmembers[$group->id] ?? [] as $member) {
                    if ($member->userid == $user->id) $membergroups[] = $group->name;
                }
            }
            $enrolled[$user->username] = [
                'userid' => (int)$user->id, 'status' => (int)$entry->status,
                'method' => $method->enrol, 'roles' => array_values($userroles), 'groups' => $membergroups,
                'start_at' => ns_iso($entry->timestart), 'end_at' => ns_iso($entry->timeend),
            ];
            if (!$method->status && !$entry->status && !$user->suspended && in_array('student', $userroles, true)) {
                $active[$user->username] = true;
            }
        }
    }
    $active = array_keys($active);
    sort($active);
    $row = ns_course($course, $teacher, $enrolmethods[$course->id] ?? []);
    $row['enrolments'] = $enrolled;
    $row['active_students'] = $active;
    $row['sections'] = [];
    foreach ($sections as $section) {
        if ($section->course != $course->id) continue;
        $row['sections'][] = [
            'id' => (int)$section->id, 'section' => (int)$section->section, 'name' => $section->name,
            'summary' => trim(strip_tags($section->summary)), 'visible' => (bool)$section->visible,
        ];
    }
    usort($row['sections'], fn($a, $b) => $a['section'] <=> $b['section']);
    $out['courses'][$short] = $row;
    foreach ($coursegroups[$course->id] ?? [] as $group) {
        $members = [];
        foreach ($groupmembers[$group->id] ?? [] as $membership) {
            $user = ns_table('user')[$membership->userid];
            $members[] = ['id' => (int)$user->id, 'username' => $user->username,
                'idnumber' => $user->idnumber, 'timeadded' => (int)$membership->timeadded];
        }
        usort($members, fn($a, $b) => $a['id'] <=> $b['id']);
        $out['groups'][$group->id] = ['id' => (int)$group->id, 'course_shortname' => $short,
            'name' => $group->name, 'description' => $group->description,
            'idnumber' => $group->idnumber, 'members' => $members];
    }
    foreach ($cms[$course->id] ?? [] as $cm) {
        $type = $modules[$cm->module]->name;
        $key = $cm->idnumber ?: $short . '-cm-' . $cm->id;
        $common = ns_module($cm, $sections[$cm->section], $short, $type);
        $module_objects[(string)$cm->id] = $cm;
        if ($type === 'assign' && $all) {
            $out['assignments'][$key] = ns_assignment($cm, $course, $common, $enrolled, $users);
        } elseif (in_array($type, ['resource', 'page', 'url'], true) && ($all || $type === 'page')) {
            $object = ns_table($type)[$cm->instance];
            $context = context_module::instance($cm->id);
            $files = $type === 'resource' ? ns_files($context->id, 'mod_resource', 'content', 0) : [];
            $out['resources'][$key] = $common + [
                'id' => (int)$object->id, 'name' => $object->name,
                'intro' => trim(strip_tags($object->intro ?? '')),
                'modified_at' => ns_iso($object->timemodified ?? 0),
                'revision' => isset($object->revision) ? (int)$object->revision : null,
                'url' => $type === 'url' ? $object->externalurl : null,
                'content' => $type === 'page' ? $object->content : null, 'files' => $files,
                'native_url' => (new moodle_url('/mod/' . $type . '/view.php', ['id' => $cm->id]))->out(false),
            ];
        } elseif ($type === 'forum') {
            ns_forum($out, $cm, $course, $common);
        }
    }
}
$out['access'] = ns_access($out, $users, $course_objects, $module_objects, $all);
ns_history($out);
if ($all) {
    $out['course_gradebooks'] = ns_gradebooks($out['courses']);
    $system = context_system::instance();
    $out['teacher_system_capabilities'] = [];
    foreach (['moodle/site:uploadusers', 'moodle/user:create', 'moodle/user:update', 'moodle/user:delete',
        'moodle/site:config', 'moodle/role:manage', 'moodle/site:configview'] as $capability) {
        $out['teacher_system_capabilities'][$capability] = has_capability($capability, $system, $teacher);
    }
    $out['course_creation'] = ns_course_creation($teacher);
}
$transaction->allow_commit();
echo json_encode($out, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR) . "\n";
