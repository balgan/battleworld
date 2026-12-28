<?php
/**
 * Application bootstrap: configuration, libraries, session and request context.
 */

define('APP_ROOT', dirname(__DIR__));
define('APP_VERSION', '4.2.7');
define('APP_BUILD', '2311');
define('APP_START', microtime(true));

$configFile = '/var/www/portal/config.php';
if (!is_file($configFile)) {
    $configFile = APP_ROOT . '/config.php';
}
require $configFile;

date_default_timezone_set('UTC');
mb_internal_encoding('UTF-8');

error_reporting(E_ALL);
ini_set('log_errors', '1');
ini_set('error_log', APP_ROOT . '/storage/logs/php_errors.log');
ini_set('display_errors', APP_DEBUG ? '1' : '0');

require APP_ROOT . '/src/lib/helpers.php';
require APP_ROOT . '/src/lib/Site.php';
require APP_ROOT . '/src/lib/Database.php';
require APP_ROOT . '/src/lib/Logger.php';
require APP_ROOT . '/src/lib/FragmentCache.php';
require APP_ROOT . '/src/lib/UserPrefs.php';
require APP_ROOT . '/src/lib/Auth.php';
require APP_ROOT . '/src/lib/Jwt.php';
require APP_ROOT . '/src/lib/Mailer.php';
require APP_ROOT . '/src/lib/Charts.php';
require APP_ROOT . '/src/lib/View.php';

Site::load(SITE_JSON);

// Request context used by the access log and the audit trail.
$GLOBALS['request_id'] = !empty($_SERVER['HTTP_X_REQUEST_ID'])
    ? substr($_SERVER['HTTP_X_REQUEST_ID'], 0, 128)
    : bin2hex(random_bytes(8));
$GLOBALS['route_name'] = '';
$GLOBALS['audit_written'] = false;
$GLOBALS['api_claims'] = null;
header('X-Request-ID: ' . preg_replace('/[^A-Za-z0-9_\-\.]/', '', $GLOBALS['request_id']));
register_shutdown_function('request_log_flush');

// Sessions are kept on local disk so the web tier has no other dependency.
$sessionDir = APP_ROOT . '/storage/sessions';
if (!is_dir($sessionDir)) {
    @mkdir($sessionDir, 0770, true);
}
if (is_dir($sessionDir) && is_writable($sessionDir)) {
    session_save_path($sessionDir);
}
ini_set('session.gc_probability', '1');
ini_set('session.gc_divisor', '200');
ini_set('session.gc_maxlifetime', '28800');
ini_set('session.use_strict_mode', '0');
session_name('PORTALSESSID');
session_set_cookie_params(0, '/');
session_start();

// Display preferences travel with the browser so they survive sign-out.
$GLOBALS['prefs'] = UserPrefs::fromCookie(isset($_COOKIE['prefs']) ? $_COOKIE['prefs'] : null);
