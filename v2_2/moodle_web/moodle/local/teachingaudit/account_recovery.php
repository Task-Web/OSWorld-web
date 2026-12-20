<?php
/** Native delegated recovery: the teacher confirms an account, never enters a password. */
require_once(__DIR__ . '/../../config.php');
require_login();
$system = context_system::instance();
require_capability('moodle/site:uploadusers', $system);
$ticket = required_param('ticket', PARAM_ALPHANUMEXT);
$state = dirname($CFG->dataroot, 2);
$config = json_decode(file_get_contents($state . '/mailhub/config.json'), true, 32, JSON_THROW_ON_ERROR);
if ($USER->email !== $config['teacher']) {
    throw new moodle_exception('nopermissions', 'error', '', 'individual account recovery');
}

/** Call only the private local notification service with its controller key. */
function recovery_mail(array $payload): array {
    global $state, $config;
    $url = parse_url($config['mail_url']);
    if (($url['scheme'] ?? '') !== 'http' || !in_array($url['host'] ?? '', ['127.0.0.1', 'localhost', '::1'], true)
            || !empty($url['user']) || !empty($url['pass']) || !empty($url['query']) || !empty($url['fragment'])
            || !in_array($url['path'] ?? '', ['', '/'], true)) {
        throw new RuntimeException('Account notification service must be local');
    }
    $key = trim(file_get_contents($state . '/control.key'));
    if ($key === '') {
        throw new RuntimeException('Account notification service is unavailable');
    }
    $context = stream_context_create(['http' => [
        'method' => 'POST', 'timeout' => 20,
        'header' => "Content-Type: application/json\r\nX-Admin-Token: " . $key,
        'content' => json_encode($payload, JSON_THROW_ON_ERROR),
    ]]);
    $body = @file_get_contents(rtrim($config['mail_url'], '/') . '/api/admin/v9/mail-adapter', false, $context);
    $reply = $body === false ? null : json_decode($body, true);
    if (!is_array($reply) || ($reply['ok'] ?? false) !== true) {
        throw new RuntimeException('Account notification service is unavailable; no completion is confirmed');
    }
    return $reply;
}

$payload = ['op' => 'account_recovery_context', 'ticket' => $ticket, 'teacher_email' => $USER->email];
$person = recovery_mail($payload);
$student = $DB->get_record('user', ['username' => $person['username'], 'deleted' => 0], '*', MUST_EXIST);
if ($student->email !== $person['student_email'] || $student->idnumber !== $person['student_number']
        || $student->auth !== 'manual' || !empty($student->suspended) || empty($student->confirmed)
        || $student->username !== 's' . $student->idnumber || is_siteadmin($student)) {
    throw new moodle_exception('invaliduser', 'error');
}
$PAGE->set_url('/local/teachingaudit/account_recovery.php', ['ticket' => $ticket]);
$PAGE->set_context($system);
$PAGE->set_pagelayout('admin');
$PAGE->set_title('Individual account recovery');
$PAGE->set_heading('Individual account recovery');
$completed = false;
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    require_sesskey();
    if (array_diff(array_keys($_POST), ['ticket', 'sesskey', 'confirm']) || !required_param('confirm', PARAM_BOOL)) {
        throw new moodle_exception('invalidrequest', 'error');
    }
    $origin = $_SERVER['HTTP_ORIGIN'] ?? '';
    if ($origin !== '' && westbridge_browserguard_origin($origin) !== westbridge_browserguard_origin($CFG->wwwroot)) {
        throw new moodle_exception('invalidrequest', 'error');
    }
    // Keep one private random handoff across refreshes and failed notifications.
    $folder = $CFG->dataroot . '/local_teachingaudit/account-recovery';
    if (!is_dir($folder) && !mkdir($folder, 0700, true)) {
        throw new RuntimeException('Private recovery handoff is unavailable');
    }
    $path = $folder . '/' . hash('sha256', $config['attempt_id'] . ':' . $student->username) . '.json';
    $lock = fopen($path . '.lock', 'c');
    if (!$lock) {
        throw new RuntimeException('Individual recovery is unavailable');
    }
    chmod($path . '.lock', 0600);
    if (!flock($lock, LOCK_EX)) {
        fclose($lock);
        throw new RuntimeException('Individual recovery is busy');
    }
    try {
        $preference = 'local_teachingaudit_recovery_' . substr(hash('sha256', $config['attempt_id']), 0, 24);
        if (is_file($path)) {
            $handoff = json_decode(file_get_contents($path), true, 16, JSON_THROW_ON_ERROR);
            if ($handoff['userid'] !== (int)$student->id || $handoff['email'] !== $student->email) {
                throw new RuntimeException('Recovery identity changed');
            }
        } else {
            if (get_user_preferences($preference, null, $student) !== null) {
                throw new RuntimeException('The original private recovery handoff is unavailable');
            }
            $handoff = ['userid' => (int)$student->id, 'email' => $student->email,
                        'password' => 'Aa1!' . bin2hex(random_bytes(18))];
            $pending = tempnam($folder, '.pending-');
            $bytes = json_encode($handoff, JSON_THROW_ON_ERROR);
            if (!$pending || dirname($pending) !== $folder || !chmod($pending, 0600)
                    || file_put_contents($pending, $bytes) !== strlen($bytes) || !rename($pending, $path)) {
                throw new RuntimeException('Private recovery handoff could not be saved');
            }
        }
        $transaction = $DB->start_delegated_transaction();
        $student = $DB->get_record('user', ['id' => $student->id], '*', MUST_EXIST);
        // Commit the idempotency binding in the same transaction as the real update.
        // A student may subsequently change the temporary password; a retry must not reset it again.
        $fingerprint = hash('sha256', $handoff['password']);
        $applied = get_user_preferences($preference, null, $student);
        if ($applied === null) {
            if (!get_auth_plugin($student->auth)->user_update_password($student, $handoff['password'])) {
                throw new RuntimeException('Native account recovery failed');
            }
            set_user_preference('auth_forcepasswordchange', 1, $student);
            set_user_preference($preference, $fingerprint, $student);
        } else if (!hash_equals($applied, $fingerprint)) {
            throw new RuntimeException('Recovery handoff differs from the native applied recovery');
        }
        $transaction->allow_commit();
        $delivery = $payload;
        $delivery['op'] = 'account_recovery_delivery';
        $delivery['student_email'] = $student->email;
        $delivery['body'] = 'Your individual recovery was requested by the delegated course teacher.'
            . "\nUsername: " . $student->username . "\nTemporary password: " . $handoff['password']
            . "\nUse the university Moodle login and change this password at your next login. Do not share it.";
        $receipt = recovery_mail($delivery);
        $completed = ($receipt['delivered'] ?? false) === true;
    } finally {
        flock($lock, LOCK_UN);
        fclose($lock);
    }
}
echo $OUTPUT->header();
if ($completed) {
    echo $OUTPUT->notification('The automated IT service completed recovery and delivered temporary credentials only to the registered student. A password change is required at next login.', 'success');
} else {
    echo html_writer::tag('p', 'This automated IT service received your private handoff. No password has been changed by opening this page.');
    echo html_writer::tag('p', s($person['student_name'] . ' — ' . $student->username . ' — ' . $student->email));
    foreach ($person['student_requests'] as $request) {
        echo html_writer::tag('h3', s($request['subject']));
        echo html_writer::tag('pre', s($request['body']), ['style' => 'white-space:pre-wrap']);
    }
    echo html_writer::start_tag('form', ['method' => 'post', 'action' => $PAGE->url]);
    foreach (['ticket' => $ticket, 'sesskey' => sesskey()] as $key => $value) {
        echo html_writer::empty_tag('input', ['type' => 'hidden', 'name' => $key, 'value' => $value]);
    }
    echo html_writer::tag('label', html_writer::empty_tag('input', ['type' => 'checkbox', 'name' => 'confirm', 'value' => 1, 'required' => 'required'])
        . ' I confirm that the registered student request authorises individual recovery for this existing identity. Keep all other credentials unchanged.');
    echo html_writer::tag('p', 'The service generates a temporary credential, requires a password change at next login, and privately notifies the registered student. Do not enter a password here.');
    echo html_writer::tag('button', 'Request individual recovery', ['type' => 'submit', 'class' => 'btn btn-primary']);
    echo html_writer::end_tag('form');
}
echo $OUTPUT->footer();
