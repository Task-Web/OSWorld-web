<?php
/**
 * Best-effort browser request filter for this isolated Moodle deployment.
 * This is not GUI attestation. HTTP clients can forge these headers and CDP
 * can issue accepted requests from inside the browser. See README.md.
 */

/** Normalize only an HTTP(S) origin; do not use the request Host as authority. */
function westbridge_browserguard_origin(string $url): ?string {
    $parts = parse_url($url);
    if ($parts === false || empty($parts['scheme']) || empty($parts['host']) ||
            isset($parts['user']) || isset($parts['pass'])) {
        return null;
    }
    $scheme = strtolower($parts['scheme']);
    if (!in_array($scheme, ['http', 'https'], true)) {
        return null;
    }
    $port = $parts['port'] ?? ($scheme === 'https' ? 443 : 80);
    $host = strtolower($parts['host']);
    $suffix = ($scheme === 'https' && $port === 443) || ($scheme === 'http' && $port === 80)
        ? '' : ':' . $port;
    return $scheme . '://' . $host . $suffix;
}

/**
 * Native document-form POST routes verified in this task's Moodle source.
 * This is deliberately not an AJAX endpoint list or a site-wide GUI proof.
 */
function westbridge_browserguard_document_post_routes(): array {
    return [
        '/login/index.php',
        '/local/teachingaudit/account_recovery.php',
        '/course/edit.php',
        '/course/modedit.php',
        '/group/group.php',
        '/group/members.php',
        '/mod/forum/post.php',
        '/grade/edit/tree/grade.php',
        '/mod/assign/view.php',
    ];
}

/** Pure scope decision; AJAX services, uploads, read navigation remain outside. */
function westbridge_browserguard_is_document_post(array $server,
        ?array $documentpostroutes = null): bool {
    if (strtoupper((string)($server['REQUEST_METHOD'] ?? '')) !== 'POST') {
        return false;
    }
    $requestpath = parse_url((string)($server['REQUEST_URI'] ?? ''), PHP_URL_PATH);
    // SCRIPT_NAME is the web server's resolved PHP script where provided. This
    // also covers PATH_INFO URLs; fall back for isolated pure-policy fixtures.
    $scriptpath = (string)($server['SCRIPT_NAME'] ?? '');
    $path = $scriptpath !== '' ? $scriptpath : $requestpath;
    $routes = $documentpostroutes ?? westbridge_browserguard_document_post_routes();
    // Do not exempt ajax=1, action names, or other client-controlled flags.
    // Native full-screen assignment grading uses /lib/ajax/service.php;
    // actual view.php POST compatibility still requires browser acceptance QA.
    return in_array($path, $routes, true);
}

/** Pure policy function; reason codes are for offline tests, never response text. */
function westbridge_browserguard_decide(array $server, string $wwwroot,
        ?array $documentpostroutes = null): array {
    $deny = static fn(string $reason): array => ['allow' => false, 'reason' => $reason];
    $expected = westbridge_browserguard_origin($wwwroot);
    if ($expected === null) {
        return $deny('invalid_configured_origin');
    }
    $method = strtoupper((string)($server['REQUEST_METHOD'] ?? ''));
    if (!in_array($method, ['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'], true)) {
        return $deny('invalid_method');
    }
    $requestpath = parse_url((string)($server['REQUEST_URI'] ?? ''), PHP_URL_PATH);
    if (in_array($method, ['GET', 'HEAD'], true) && $requestpath === '/login/index.php' &&
            empty($server['HTTP_COOKIE'])) {
        // A narrow logged-out health page exception; never permit login POSTs
        // or a request carrying any authenticated/session cookie this way.
        return ['allow' => true, 'reason' => 'anonymous_login_health'];
    }
    $site = (string)($server['HTTP_SEC_FETCH_SITE'] ?? '');
    $mode = (string)($server['HTTP_SEC_FETCH_MODE'] ?? '');
    $dest = (string)($server['HTTP_SEC_FETCH_DEST'] ?? '');
    // Ordinary browsers may omit Fetch Metadata on a plain HTTP private origin.
    // Native Moodle authentication, CSRF and capabilities remain authoritative.
    $unavailable = str_starts_with($expected, 'http://') && $site === '' &&
        $mode === '' && $dest === '' && ($server['HTTP_SEC_FETCH_USER'] ?? '') === '';
    if (!$unavailable && (!in_array($site, ['none', 'same-origin', 'same-site', 'cross-site'], true) ||
            !in_array($mode, ['navigate', 'same-origin', 'cors', 'no-cors'], true) ||
            !in_array($dest, ['audio', 'audioworklet', 'document', 'embed', 'empty', 'font',
                'frame', 'iframe', 'image', 'json', 'manifest', 'object', 'paintworklet',
                'report', 'script', 'serviceworker', 'sharedworker', 'style', 'track',
                'video', 'webidentity', 'worker', 'xslt'], true))) {
        return $deny('missing_or_invalid_fetch_metadata');
    }
    $safe = in_array($method, ['GET', 'HEAD'], true);
    $navigation = $mode === 'navigate' && in_array($dest, ['document', 'iframe', 'frame'], true);
    // Links from the mailbox, Slack, bookmarks and the address bar are allowed.
    // This also retains Moodle's existing CSRF checks on GET actions.
    if ($safe && ($navigation || $unavailable)) {
        return ['allow' => true, 'reason' => $unavailable
            ? 'native_read_without_fetch_metadata' : 'browser_navigation'];
    }
    // Moodle AJAX, uploads, media and form submissions must come from its own
    // origin, even when mail/Slack use other ports on the same local host.
    if (!$unavailable && $site !== 'same-origin') {
        return $deny('non_same_origin_request');
    }
    $hasorigin = isset($server['HTTP_ORIGIN']) && $server['HTTP_ORIGIN'] !== '';
    $hasreferer = isset($server['HTTP_REFERER']) && $server['HTTP_REFERER'] !== '';
    if ($hasorigin && westbridge_browserguard_origin((string)$server['HTTP_ORIGIN']) !== $expected) {
        return $deny('origin_mismatch');
    }
    if ($hasreferer && westbridge_browserguard_origin((string)$server['HTTP_REFERER']) !== $expected) {
        return $deny('referer_mismatch');
    }
    if (!$safe && !$hasorigin && !$hasreferer) {
        return $deny('unsafe_request_without_origin_context');
    }
    if (!$unavailable && westbridge_browserguard_is_document_post($server, $documentpostroutes)) {
        if ($mode !== 'navigate' || $dest !== 'document') {
            return $deny('document_form_requires_document_navigation');
        }
        if (($server['HTTP_SEC_FETCH_USER'] ?? '') !== '?1') {
            return $deny('document_form_requires_user_activation');
        }
    }
    return ['allow' => true, 'reason' => $unavailable
        ? 'same_origin_request_without_fetch_metadata' : 'same_origin_browser_request'];
}

/** Entry point called before Moodle setup; the cli-server SAPI is not exempt. */
function westbridge_browserguard_enforce(string $wwwroot): void {
    if (PHP_SAPI === 'cli') {
        return;
    }
    $routes = defined('WESTBRIDGE_BROWSERGUARD_DOCUMENT_POST_ROUTES')
        ? WESTBRIDGE_BROWSERGUARD_DOCUMENT_POST_ROUTES : null;
    $decision = westbridge_browserguard_decide($_SERVER, $wwwroot, $routes);
    if ($decision['allow']) {
        return;
    }
    http_response_code(403);
    header('Content-Type: text/plain; charset=utf-8');
    header('Cache-Control: private, no-store, max-age=0');
    header('Pragma: no-cache');
    header('Vary: Sec-Fetch-Site, Sec-Fetch-Mode, Sec-Fetch-Dest, Sec-Fetch-User, Origin, Referer');
    header('X-Content-Type-Options: nosniff');
    echo "This request could not be accepted. Please use the university learning environment in your browser.\n";
    exit;
}
