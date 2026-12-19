<?php
// Trusted setup only. The request is supplied over stdin, never HTTP or argv.
define('CLI_SCRIPT', true);
$request = json_decode(stream_get_contents(STDIN), true, 8, JSON_THROW_ON_ERROR);
if (!is_array($request) || !is_string($request['native_config'] ?? null)
        || !is_string($request['password'] ?? null) || strlen($request['password']) < 32) {
    throw new RuntimeException('Invalid trusted teacher login request');
}
$nativeconfig = realpath($request['native_config']);
if ($nativeconfig === false || basename($nativeconfig) !== 'config.php') {
    throw new RuntimeException('Missing native Moodle configuration');
}
require_once($nativeconfig);
$teacher = $DB->get_record('user', ['username' => 'ehart', 'deleted' => 0], '*', MUST_EXIST);
if ($teacher->auth !== 'manual' || is_siteadmin($teacher)) {
    throw new RuntimeException('Unexpected teacher authentication configuration');
}
if (!update_internal_user_password($teacher, $request['password'])) {
    throw new RuntimeException('Native teacher password update failed');
}
echo json_encode(['username' => 'ehart', 'updated' => true], JSON_THROW_ON_ERROR) . "\n";
