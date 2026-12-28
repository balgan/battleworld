<?php
/**
 * Common bootstrap for every entry point (index.php, download.php, admin).
 */

define('APP_ROOT', dirname(__DIR__));
define('PUBLIC_DIR', APP_ROOT . '/public');

$config = require APP_ROOT . '/src/config.php';

if (!empty($config['debug'])) {
    error_reporting(E_ALL);
    ini_set('display_errors', '1');
    ini_set('display_startup_errors', '1');
    ini_set('html_errors', '1');
}

date_default_timezone_set($config['timezone']);

define('DATA_DIR', $config['paths']['data']);
define('UPLOAD_DIR', $config['paths']['uploads']);
define('DOCUMENT_DIR', $config['paths']['documents']);

require_once APP_ROOT . '/src/lib/helpers.php';
require_once APP_ROOT . '/src/lib/colors.php';
require_once APP_ROOT . '/src/lib/icons.php';
require_once APP_ROOT . '/src/lib/brand.php';
require_once APP_ROOT . '/src/lib/storage.php';

// ---------------------------------------------------------------------------
// Site data
// ---------------------------------------------------------------------------

$site_file = getenv('BW_SITE_JSON');
if (!$site_file && !empty($_SERVER['BW_SITE_JSON'])) {
    $site_file = $_SERVER['BW_SITE_JSON'];
}
if (!$site_file) {
    $site_file = $config['site_data'];
}

$site = json_decode((string) file_get_contents($site_file), true);
if (!is_array($site) || empty($site['company'])) {
    header('HTTP/1.1 503 Service Unavailable');
    header('Retry-After: 300');
    echo '<h1>Site temporarily unavailable</h1><p>We are carrying out maintenance. Please try again shortly.</p>';
    exit;
}

define('SITE_DATA_FILE', $site_file);

$company   = $site['company'];
$profile   = isset($site['profile']) ? $site['profile'] : array();
$employees = isset($site['employees']) ? $site['employees'] : array();
$theme     = theme_resolve(isset($company['theme']) ? $company['theme'] : array());

$base_url = rtrim($config['base_url'] !== '' ? $config['base_url'] : arr($company, 'urls.www', ''), '/');
define('BASE_URL', $base_url);

storage_init();
