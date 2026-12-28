<?php
/**
 * Session authentication and role checks.
 */

function current_user()
{
    static $loaded = false;
    static $user = null;
    if ($loaded) {
        return $user;
    }
    $loaded = true;
    if (empty($_SESSION['uid'])) {
        return null;
    }
    $row = db_row('SELECT * FROM users WHERE id = $1', array((int)$_SESSION['uid']));
    if (!$row || !pg_bool($row['is_active'])) {
        unset($_SESSION['uid'], $_SESSION['username'], $_SESSION['role']);
        return null;
    }
    $_SESSION['username'] = $row['username'];
    $_SESSION['role'] = $row['role'];
    $user = $row;
    return $user;
}

function is_staff($user = null)
{
    if ($user === null) {
        $user = current_user();
    }
    return $user && in_array($user['role'], array('staff', 'admin'), true);
}

function is_admin($user = null)
{
    if ($user === null) {
        $user = current_user();
    }
    return $user && $user['role'] === 'admin';
}

function home_for($user)
{
    if (is_staff($user) && empty($user['customer_id'])) {
        return '/admin';
    }
    return '/dashboard';
}

/** Staff without a customer record see shared detail pages inside the back-office layout. */
function layout_for($user)
{
    return is_staff($user) && empty($user['customer_id']) ? 'admin' : 'app';
}

function sign_in($user)
{
    $_SESSION['uid'] = (int)$user['id'];
    $_SESSION['username'] = $user['username'];
    $_SESSION['role'] = $user['role'];
    $_SESSION['signed_in_at'] = time();
}

function sign_out()
{
    $_SESSION = array();
    if (ini_get('session.use_cookies')) {
        setcookie(session_name(), '', time() - 3600, '/');
    }
    session_destroy();
}

function require_login()
{
    $user = current_user();
    if (!$user) {
        $uri = isset($_SERVER['REQUEST_URI']) ? $_SERVER['REQUEST_URI'] : '/';
        redirect(url('/login', array('next' => $uri)));
    }
    return $user;
}

/** Customer area: any signed-in account linked to a customer record. */
function require_customer()
{
    $user = require_login();
    if (empty($user['customer_id'])) {
        if (is_staff($user)) {
            redirect('/admin');
        }
        fail_page(403, 'Account not linked', 'Your sign-in is not linked to ' . a_or_an(vocab('customer')) . ' ' . vocab('customer') . ' record yet. Please contact support.');
    }
    return $user;
}

function require_staff()
{
    $user = require_login();
    if (!is_staff($user)) {
        audit('access_denied', request_path());
        fail_page(403, 'Access denied', 'This area is restricted to ' . e(site('company.short_name', 'company')) . ' staff.');
    }
    return $user;
}

function require_admin()
{
    $user = require_login();
    if (!is_admin($user)) {
        audit('access_denied', request_path());
        fail_page(403, 'Access denied', 'You need the administrator role to open this page.');
    }
    return $user;
}

function customer_by_id($id)
{
    $row = db_row('SELECT * FROM customers WHERE id = $1', array((int)$id));
    if ($row) {
        $row['extra'] = json_field($row['extra']);
    }
    return $row;
}
