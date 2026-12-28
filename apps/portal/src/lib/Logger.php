<?php
/**
 * Audit trail (database) and structured access log (storage/logs/app.log).
 */

function client_ip()
{
    if (!empty($_SERVER['HTTP_X_FORWARDED_FOR'])) {
        $parts = explode(',', $_SERVER['HTTP_X_FORWARDED_FOR']);
        return trim($parts[0]);
    }
    return isset($_SERVER['REMOTE_ADDR']) ? $_SERVER['REMOTE_ADDR'] : '';
}

function user_agent()
{
    return isset($_SERVER['HTTP_USER_AGENT']) ? substr($_SERVER['HTTP_USER_AGENT'], 0, 500) : '';
}

/** Name recorded for the current actor: session user, API token subject, or null. */
function actor_name()
{
    if (!empty($_SESSION['username'])) {
        return $_SESSION['username'];
    }
    if (!empty($GLOBALS['api_claims']['username'])) {
        return (string)$GLOBALS['api_claims']['username'];
    }
    return null;
}

function audit($action, $detail = null, $username = null)
{
    if ($username === null) {
        $username = actor_name();
    }
    $GLOBALS['audit_written'] = true;
    if (db()->unavailable) {
        return;
    }
    db()->execute(
        'INSERT INTO audit_log (username, action, detail, ip, user_agent) VALUES ($1, $2, $3, $4, $5)',
        array($username, $action, $detail, client_ip(), user_agent())
    );
}

/** Shutdown handler: one JSON line per request, plus a fallback audit row for signed-in activity. */
function request_log_flush()
{
    $user = actor_name();
    if ($user !== null && !$GLOBALS['audit_written'] && $GLOBALS['route_name'] !== '') {
        $query = isset($_SERVER['QUERY_STRING']) ? $_SERVER['QUERY_STRING'] : '';
        audit($GLOBALS['route_name'], $query !== '' ? substr($query, 0, 500) : null, $user);
    }

    $role = null;
    if (!empty($_SESSION['role'])) {
        $role = $_SESSION['role'];
    } elseif (!empty($GLOBALS['api_claims']['role'])) {
        $role = (string)$GLOBALS['api_claims']['role'];
    }

    $entry = array(
        'timestamp' => gmdate('Y-m-d\TH:i:s') . sprintf('.%03dZ', (int)((microtime(true) - floor(microtime(true))) * 1000)),
        'app' => 'portal',
        'request_id' => $GLOBALS['request_id'],
        'ip' => client_ip(),
        'remote_addr' => isset($_SERVER['REMOTE_ADDR']) ? $_SERVER['REMOTE_ADDR'] : '',
        'user' => $user,
        'role' => $role,
        'method' => isset($_SERVER['REQUEST_METHOD']) ? $_SERVER['REQUEST_METHOD'] : '',
        'path' => request_path(),
        'query' => isset($_SERVER['QUERY_STRING']) ? $_SERVER['QUERY_STRING'] : '',
        'status' => http_response_code(),
        'route' => $GLOBALS['route_name'],
        'duration_ms' => round((microtime(true) - APP_START) * 1000, 1),
        'bytes_in' => isset($_SERVER['CONTENT_LENGTH']) ? (int)$_SERVER['CONTENT_LENGTH'] : 0,
        'host' => isset($_SERVER['HTTP_HOST']) ? $_SERVER['HTTP_HOST'] : '',
        'referer' => isset($_SERVER['HTTP_REFERER']) ? $_SERVER['HTTP_REFERER'] : '',
        'user_agent' => user_agent(),
        'session' => session_id() !== '' ? substr(sha1(session_id()), 0, 12) : null,
    );
    $line = json_encode($entry, JSON_UNESCAPED_SLASHES | JSON_PARTIAL_OUTPUT_ON_ERROR);
    if ($line !== false) {
        @file_put_contents(APP_ROOT . '/storage/logs/app.log', $line . "\n", FILE_APPEND | LOCK_EX);
    }
}
