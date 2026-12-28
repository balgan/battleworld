<?php
/**
 * Profile, password and display preferences.
 */

function profile_index()
{
    $user = require_login();
    $cid = isset($_REQUEST['customer_id']) && $_REQUEST['customer_id'] !== ''
        ? (int)$_REQUEST['customer_id']
        : (int)$user['customer_id'];
    if (!$cid) {
        redirect(is_staff($user) ? '/admin' : '/dashboard');
    }

    if (is_post()) {
        $data = $_POST;
        unset($data['customer_id']);
        if (!isset($data['display_name'])) {
            $existing = customer_by_id($cid);
            if ($existing && $existing['type'] === 'business' && !empty($data['company_name'])) {
                $data['display_name'] = $data['company_name'];
            } elseif (isset($data['first_name'], $data['last_name'])) {
                $data['display_name'] = trim($data['first_name'] . ' ' . $data['last_name']);
            }
        }
        $ok = db()->update('customers', $data, 'id', $cid);
        if ($ok && $cid === (int)$user['customer_id']) {
            if (isset($data['first_name'], $data['last_name']) && !isset($data['full_name'])) {
                $data['full_name'] = trim($data['first_name'] . ' ' . $data['last_name']);
            }
            $ok = db()->update('users', $data, 'id', (int)$user['id']);
        }
        if ($ok) {
            audit('update_profile', 'customer_id=' . $cid . ' fields=' . implode(',', array_keys($data)));
            flash('success', 'Your details have been updated.');
        } else {
            flash('error', APP_DEBUG ? 'Database error: ' . db()->error : 'We could not save your changes. Please check the values and try again.');
        }
        redirect(url('/profile', $cid === (int)$user['customer_id'] ? array() : array('customer_id' => $cid)));
    }

    $customer = customer_by_id($cid);
    if (!$customer) {
        not_found('We could not find that ' . vocab('customer') . ' record.');
    }
    $card = db_row('SELECT * FROM payment_methods WHERE customer_id = $1 ORDER BY id DESC LIMIT 1', array($cid));
    $login = db_row('SELECT username, email, last_login, created_at FROM users WHERE customer_id = $1 ORDER BY id LIMIT 1', array($cid));

    audit('view_profile', 'customer_id=' . $cid);
    render('customer/profile', array(
        'title' => 'Profile',
        'nav' => layout_for($user) === 'admin' ? 'customers' : 'profile',
        'user' => $user,
        'customer' => $customer,
        'card' => $card,
        'login' => $login,
        'own' => $cid === (int)$user['customer_id'],
    ), layout_for($user));
}

function profile_password()
{
    $user = require_login();
    if (is_post()) {
        $current = isset($_POST['current_password']) ? (string)$_POST['current_password'] : '';
        $new = isset($_POST['new_password']) ? (string)$_POST['new_password'] : '';
        $confirm = isset($_POST['confirm_password']) ? (string)$_POST['confirm_password'] : '';
        if (md5($current) !== $user['password_md5']) {
            flash('error', 'Your current password is not correct.');
        } elseif (strlen($new) < 6) {
            flash('error', 'Choose a new password with at least 6 characters.');
        } elseif ($new !== $confirm) {
            flash('error', 'The new passwords do not match.');
        } else {
            db_exec('UPDATE users SET password_md5 = $1 WHERE id = $2', array(md5($new), (int)$user['id']));
            audit('change_password');
            flash('success', 'Your password has been changed.');
        }
    }
    redirect(empty($user['customer_id']) ? '/admin' : '/profile#security');
}

function preferences_save()
{
    $user = require_login();
    if (is_post()) {
        $prefs = prefs();
        $prefs->per_page = (int)param('per_page', 10);
        $prefs->density = param('density') === 'compact' ? 'compact' : 'comfortable';
        $format = (string)param('date_format', 'M j, Y');
        $prefs->date_format = isset(UserPrefs::$dateFormats[$format]) ? $format : 'M j, Y';
        $prefs->save();
        audit('update_preferences', 'per_page=' . $prefs->per_page . ' density=' . $prefs->density);
        flash('success', 'Display preferences saved on this browser.');
    }
    $back = isset($_SERVER['HTTP_REFERER']) ? parse_url($_SERVER['HTTP_REFERER'], PHP_URL_PATH) : '';
    redirect($back ? $back : (empty($user['customer_id']) ? '/admin' : '/profile'));
}
