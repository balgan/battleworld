<?php
/**
 * General helpers: escaping, URLs, redirects, flash messages, formatting.
 */

function e($value)
{
    return htmlspecialchars((string)$value, ENT_QUOTES, 'UTF-8');
}

function param($name, $default = '')
{
    if (isset($_POST[$name])) {
        return $_POST[$name];
    }
    if (isset($_GET[$name])) {
        return $_GET[$name];
    }
    return $default;
}

function is_post()
{
    return isset($_SERVER['REQUEST_METHOD']) && $_SERVER['REQUEST_METHOD'] === 'POST';
}

function request_path()
{
    $uri = isset($_SERVER['REQUEST_URI']) ? $_SERVER['REQUEST_URI'] : '/';
    $path = parse_url($uri, PHP_URL_PATH);
    if ($path === null || $path === false || $path === '') {
        $path = '/';
    }
    if (strlen($path) > 1) {
        $path = rtrim($path, '/');
    }
    return $path;
}

function url($path, $params = array())
{
    $query = $params ? '?' . http_build_query($params) : '';
    return $path . $query;
}

/** Current URL with some query parameters replaced (used by sort links and pagers). */
function url_with($changes)
{
    $params = $_GET;
    foreach ($changes as $k => $v) {
        if ($v === null) {
            unset($params[$k]);
        } else {
            $params[$k] = $v;
        }
    }
    return url(request_path(), $params);
}

function redirect($to)
{
    header('Location: ' . $to);
    exit;
}

function flash($type, $message)
{
    if (!isset($_SESSION['flash'])) {
        $_SESSION['flash'] = array();
    }
    $_SESSION['flash'][] = array('type' => $type, 'message' => $message);
}

function take_flashes()
{
    $items = isset($_SESSION['flash']) ? $_SESSION['flash'] : array();
    unset($_SESSION['flash']);
    return $items;
}

function money($amount)
{
    return '$' . number_format((float)$amount, 2);
}

function fmt_date($value, $fallback = '-')
{
    if ($value === null || $value === '') {
        return $fallback;
    }
    $ts = strtotime($value);
    if ($ts === false) {
        return (string)$value;
    }
    return date(prefs()->dateFormat(), $ts);
}

function fmt_datetime($value, $fallback = '-')
{
    if ($value === null || $value === '') {
        return $fallback;
    }
    $ts = strtotime($value);
    if ($ts === false) {
        return (string)$value;
    }
    return date(prefs()->dateFormat() . ' g:i A', $ts);
}

/** Render a profile-defined field value: dates are reformatted, everything else passes through. */
function fmt_field($value)
{
    if (is_array($value)) {
        $value = implode(', ', array_map('strval', $value));
    }
    $value = (string)$value;
    if ($value === '') {
        return '-';
    }
    if (preg_match('/^\d{4}-\d{2}-\d{2}$/', $value)) {
        return fmt_date($value);
    }
    if (preg_match('/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/', $value)) {
        return fmt_datetime($value);
    }
    return $value;
}

/** Table cell for a free-form field value: short values stay on one line, long text gets room to wrap. */
function field_cell($value)
{
    $text = fmt_field($value);
    $class = mb_strlen($text) <= 22 ? 'nowrap' : 'cell-text';
    return '<td class="' . $class . '">' . e($text) . '</td>';
}

function time_ago($value)
{
    $ts = strtotime((string)$value);
    if (!$ts) {
        return '';
    }
    $diff = time() - $ts;
    if ($diff < 0) {
        return fmt_date($value);
    }
    if ($diff < 60) {
        return 'just now';
    }
    if ($diff < 3600) {
        $n = (int)floor($diff / 60);
        return $n . ' minute' . ($n === 1 ? '' : 's') . ' ago';
    }
    if ($diff < 86400) {
        $n = (int)floor($diff / 3600);
        return $n . ' hour' . ($n === 1 ? '' : 's') . ' ago';
    }
    if ($diff < 86400 * 14) {
        $n = (int)floor($diff / 86400);
        return $n . ' day' . ($n === 1 ? '' : 's') . ' ago';
    }
    return fmt_date($value);
}

function fmt_bytes($bytes)
{
    $bytes = (int)$bytes;
    if ($bytes >= 1048576) {
        return number_format($bytes / 1048576, 1) . ' MB';
    }
    if ($bytes >= 1024) {
        return number_format($bytes / 1024, 0) . ' KB';
    }
    return $bytes . ' B';
}

function pg_bool($value)
{
    return $value === 't' || $value === true || $value === '1' || $value === 1;
}

function initials($name)
{
    $parts = preg_split('/\s+/', trim(strip_tags((string)$name)));
    $out = '';
    foreach ($parts as $p) {
        if ($p !== '' && ctype_alpha(substr($p, 0, 1))) {
            $out .= strtoupper(substr($p, 0, 1));
        }
        if (strlen($out) >= 2) {
            break;
        }
    }
    return $out !== '' ? $out : '?';
}

function mask_tail($value, $visible = 4)
{
    $value = (string)$value;
    $len = strlen($value);
    if ($len <= $visible) {
        return $value;
    }
    $masked = preg_replace('/[A-Za-z0-9]/', '•', substr($value, 0, $len - $visible));
    return $masked . substr($value, -$visible);
}

function mask_email($email)
{
    $email = (string)$email;
    $at = strpos($email, '@');
    if ($at === false || $at < 1) {
        return $email;
    }
    return substr($email, 0, 1) . str_repeat('•', max(3, $at - 1)) . substr($email, $at);
}

/** Map a free-form status label to one of the pill colour classes. First matching group wins. */
function status_class($status)
{
    $s = strtolower(trim((string)$status));
    if ($s === 'new') {
        return 'info';
    }
    $groups = array(
        'bad' => array('overdue', 'cancel', 'no-show', 'no show', 'denied', 'declin', 'reject', 'fail', 'lost', 'delinquent',
            'abnormal', 'void', 'default', 'expired', 'suspend', 'dispute', 'exception', 'terminated', 'withdrawn', 'past due',
            'lapsed', 'recalled', 'damaged', 'returned', 'non-renew', 'non-payment', 'dropped', 'frozen', 'at risk', 'unpaid'),
        'info' => array('assigned', 'scheduled', 'progress', 'transit', 'received', 'booked', 'planned', 'discovery',
            'underwriting', 'dispatched', 'picking', 'picked', 'in production', 'ongoing', 'upcoming', 'checked in', 'running',
            'preconstruction', 'in preparation', 'trial', 'renewal offered'),
        'warn' => array('open', 'pending', 'prelim', 'review', 'hold', 'await', 'waiting', 'draft', 'processing', 'submitted',
            'quoted', 'delayed', 'waitlist', 'requested', 'negotiat', 'investigat', 'backorder', 'ready for', 'notice',
            'proposed', 'estimated', 'punch list', 'pledged', 'claim filed', 'incomplete'),
        'ok' => array('paid', 'complete', 'final', 'active', 'deliver', 'approved', 'closed', 'settled', 'resolved', 'won',
            'issued', 'cleared', 'confirmed', 'funded', 'signed', 'shipped', 'accepted', 'passed', 'enrolled', 'current',
            'released', 'installed', 'fulfilled', 'graduated', 'graded', 'attended', 'granted', 'clean', 'filed', 'posted',
            'served', 'registered', 'checked out', 'transmitted', 'billed'),
    );
    foreach ($groups as $class => $needles) {
        foreach ($needles as $needle) {
            if (strpos($s, $needle) !== false) {
                return $class;
            }
        }
    }
    return 'neutral';
}

function status_pill($status)
{
    return '<span class="pill pill-' . status_class($status) . '">' . e($status) . '</span>';
}

function paginate($total, $page, $perPage)
{
    $total = max(0, (int)$total);
    $perPage = max(1, (int)$perPage);
    $pages = max(1, (int)ceil($total / $perPage));
    $page = min(max(1, (int)$page), $pages);
    return array(
        'total' => $total,
        'page' => $page,
        'per_page' => $perPage,
        'pages' => $pages,
        'offset' => ($page - 1) * $perPage,
        'from' => $total ? ($page - 1) * $perPage + 1 : 0,
        'to' => min($total, $page * $perPage),
    );
}

function json_field($value)
{
    if (is_array($value)) {
        return $value;
    }
    $decoded = json_decode((string)$value, true);
    return is_array($decoded) ? $decoded : array();
}

function content_type_for($filename)
{
    $ext = strtolower(pathinfo($filename, PATHINFO_EXTENSION));
    $map = array(
        'pdf' => 'application/pdf', 'png' => 'image/png', 'jpg' => 'image/jpeg', 'jpeg' => 'image/jpeg',
        'gif' => 'image/gif', 'txt' => 'text/plain', 'csv' => 'text/csv', 'doc' => 'application/msword',
        'docx' => 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'xlsx' => 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    );
    return isset($map[$ext]) ? $map[$ext] : 'application/octet-stream';
}

function card_brand($number)
{
    $n = preg_replace('/\D/', '', (string)$number);
    if (preg_match('/^4/', $n)) {
        return 'Visa';
    }
    if (preg_match('/^(5[1-5]|2[2-7])/', $n)) {
        return 'Mastercard';
    }
    if (preg_match('/^3[47]/', $n)) {
        return 'American Express';
    }
    if (preg_match('/^(6011|65)/', $n)) {
        return 'Discover';
    }
    return 'Card';
}

function prefs()
{
    return $GLOBALS['prefs'];
}

function per_page()
{
    return prefs()->perPage();
}
