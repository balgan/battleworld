<?php
/**
 * Sign-in, registration and password recovery.
 */

function auth_home()
{
    $user = current_user();
    redirect($user ? home_for($user) : '/login');
}

function auth_health()
{
    header('Content-Type: application/json');
    $ok = db()->execute('SELECT 1') !== false;
    if (!$ok) {
        http_response_code(503);
    }
    echo json_encode(array('status' => $ok ? 'ok' : 'degraded', 'version' => APP_VERSION, 'time' => gmdate('c')));
}

function auth_login()
{
    $next = isset($_REQUEST['next']) ? (string)$_REQUEST['next'] : '';
    $existing = current_user();
    if ($existing && !is_post()) {
        redirect($next !== '' ? $next : home_for($existing));
    }

    $error = '';
    $username = '';
    if (is_post()) {
        $username = isset($_POST['username']) ? (string)$_POST['username'] : '';
        $password = isset($_POST['password']) ? (string)$_POST['password'] : '';

        $sql = "SELECT * FROM users WHERE username = '" . $username . "' AND password_md5 = '" . md5($password) . "'";
        $result = db()->query($sql);

        if ($result === false) {
            $error = APP_DEBUG
                ? 'Database error: ' . db()->error
                : 'We could not sign you in right now. Please try again in a moment.';
        } else {
            $user = pg_fetch_assoc($result);
            if ($user && isset($user['id'], $user['username'])) {
                if (isset($user['is_active']) && !pg_bool($user['is_active'])) {
                    $error = 'This account has been deactivated. Please contact support.';
                    audit('login_failed', 'account disabled', $user['username']);
                } else {
                    sign_in($user);
                    db()->execute('UPDATE users SET last_login = now(), failed_logins = 0 WHERE id = $1', array((int)$user['id']));
                    audit('login', 'role=' . (isset($user['role']) ? $user['role'] : ''), $user['username']);
                    redirect($next !== '' ? $next : home_for($user));
                }
            } else {
                $known = db()->query("SELECT id FROM users WHERE username = '" . $username . "'");
                if ($known && pg_num_rows($known) > 0) {
                    $error = 'The password you entered is incorrect.';
                    db()->execute('UPDATE users SET failed_logins = failed_logins + 1 WHERE username = $1', array($username));
                    audit('login_failed', 'bad password', $username);
                } else {
                    $error = 'We could not find an account with that username.';
                    audit('login_failed', 'unknown username', $username);
                }
            }
        }
    }

    render('auth/login', array(
        'title' => 'Sign in',
        'error' => $error,
        'username' => $username,
        'next' => $next,
    ), 'auth');
}

function auth_logout()
{
    if (current_user()) {
        audit('logout');
    }
    sign_out();
    redirect('/login?signed_out=1');
}

function new_customer_number()
{
    $spec = explode(':', (string)site('profile.portal.customer.id_gen', 'id:CUS:8'));
    $prefix = isset($spec[1]) ? $spec[1] : 'CUS';
    $digits = isset($spec[2]) ? max(4, (int)$spec[2]) : 8;
    do {
        $number = '';
        for ($i = 0; $i < $digits; $i++) {
            $number .= mt_rand(0, 9);
        }
        $candidate = $prefix . '-' . $number;
    } while (db_value('SELECT 1 FROM customers WHERE customer_no = $1', array($candidate)));
    return $candidate;
}

function auth_register()
{
    $kind = (string)site('profile.portal.customer.type', 'individual');
    $errors = array();
    $form = array('type' => $kind === 'business' ? 'business' : 'individual', 'first_name' => '', 'last_name' => '',
        'company_name' => '', 'email' => '', 'phone' => '', 'dob' => '', 'username' => '');

    if (is_post()) {
        foreach ($form as $k => $v) {
            if (isset($_POST[$k]) && is_string($_POST[$k])) {
                $form[$k] = trim($_POST[$k]);
            }
        }
        if ($kind !== 'mixed') {
            $form['type'] = $kind === 'business' ? 'business' : 'individual';
        } elseif (!in_array($form['type'], array('individual', 'business'), true)) {
            $form['type'] = 'individual';
        }
        $password = isset($_POST['password']) ? (string)$_POST['password'] : '';
        $confirm = isset($_POST['password_confirm']) ? (string)$_POST['password_confirm'] : '';

        if ($form['first_name'] === '' || $form['last_name'] === '') {
            $errors[] = 'Please enter your first and last name.';
        }
        if ($form['type'] === 'business' && $form['company_name'] === '') {
            $errors[] = 'Please enter the company name.';
        }
        if (!filter_var($form['email'], FILTER_VALIDATE_EMAIL)) {
            $errors[] = 'Please enter a valid email address.';
        }
        if (!preg_match('/^[A-Za-z0-9._\-]{3,32}$/', $form['username'])) {
            $errors[] = 'Usernames are 3 to 32 characters: letters, numbers, dots, dashes or underscores.';
        } elseif (db_value('SELECT 1 FROM users WHERE username = $1', array($form['username']))) {
            $errors[] = 'The username "' . $form['username'] . '" is already registered. Try signing in instead.';
        }
        if (strlen($password) < 6) {
            $errors[] = 'Choose a password with at least 6 characters.';
        } elseif ($password !== $confirm) {
            $errors[] = 'The passwords do not match.';
        }

        if (!$errors) {
            $displayName = $form['type'] === 'business' ? $form['company_name'] : $form['first_name'] . ' ' . $form['last_name'];

            $customer = array_merge(array('display_name' => $displayName, 'extra' => '{}'), $_POST);
            $customer['type'] = $form['type'];
            $customer['id'] = (int)db_value('SELECT COALESCE(MAX(id), 1000) + 1 FROM customers');
            $customer['customer_no'] = new_customer_number();
            $customer['created_at'] = date('Y-m-d H:i:s');
            $created = db()->insert('customers', $customer, 'id');

            $userId = false;
            if ($created !== false) {
                $account = array_merge(array('role' => 'customer', 'is_active' => 't'), $_POST);
                unset($account['id']);
                $account['password_md5'] = md5($password);
                $account['customer_id'] = (int)$customer['id'];
                $account['full_name'] = $form['first_name'] . ' ' . $form['last_name'];
                $account['created_at'] = date('Y-m-d H:i:s');
                $userId = db()->insert('users', $account, 'id');
            }

            if ($created === false || $userId === false) {
                $errors[] = APP_DEBUG
                    ? 'Database error: ' . db()->error
                    : 'We could not create your account. Please check your details and try again.';
            } else {
                $user = db_row('SELECT * FROM users WHERE id = $1', array((int)$userId));
                sign_in($user);
                audit('register', 'customer_id=' . $customer['id'] . ' customer_no=' . $customer['customer_no'], $user['username']);
                send_mail($form['email'], 'Welcome to ' . site('profile.portal.name'),
                    "Hello " . $form['first_name'] . ",\n\nYour " . site('profile.portal.name') . " account is ready. Your "
                    . site('profile.portal.customer.id_label') . ' is ' . $customer['customer_no'] . ".\n\nSign in at " . portal_base_url() . "/login\n");
                flash('success', 'Welcome to ' . site('profile.portal.name') . '. Your ' . site('profile.portal.customer.id_label')
                    . ' is ' . $customer['customer_no'] . '.');
                redirect(home_for($user));
            }
        }
    }

    render('auth/register', array(
        'title' => 'Create your account',
        'errors' => $errors,
        'form' => $form,
        'kind' => $kind,
        'wide' => true,
    ), 'auth');
}

function auth_forgot()
{
    $error = '';
    $sent = '';
    $username = '';
    if (is_post()) {
        $username = isset($_POST['username']) ? trim((string)$_POST['username']) : '';
        $user = db_row('SELECT * FROM users WHERE username = $1', array($username));
        if (!$user) {
            $error = 'No account is registered with the username "' . $username . '".';
            audit('password_reset_failed', 'unknown username', $username);
        } else {
            $token = md5($user['username'] . date('Ymd'));
            db_exec('UPDATE users SET reset_token = $1, reset_expires = $2 WHERE id = $3',
                array($token, date('Y-m-d 23:59:59'), (int)$user['id']));
            $link = portal_base_url() . url('/reset', array('user' => $user['username'], 'token' => $token));
            send_mail($user['email'], 'Reset your ' . site('profile.portal.name') . ' password',
                "We received a request to reset the password for " . $user['username'] . ".\n\nUse this link before midnight (UTC):\n"
                . $link . "\n\nIf you did not ask for this you can ignore this message.\n");
            audit('password_reset_requested', null, $user['username']);
            $sent = 'We sent a reset link to ' . mask_email($user['email']) . '. The link can be used until midnight tonight.';
        }
    }
    render('auth/forgot', array(
        'title' => 'Reset your password',
        'error' => $error,
        'sent' => $sent,
        'username' => $username,
    ), 'auth');
}

function auth_reset()
{
    $username = (string)param('user');
    $token = (string)param('token');
    $error = '';
    $user = null;
    if ($username !== '' && $token !== '') {
        $user = db_row('SELECT * FROM users WHERE username = $1 AND reset_token = $2', array($username, $token));
        if ($user && strtotime((string)$user['reset_expires']) < time()) {
            $user = null;
        }
    }
    if (!$user) {
        render('auth/reset', array(
            'title' => 'Reset link expired',
            'invalid' => true,
            'error' => '',
            'username' => $username,
            'token' => $token,
        ), 'auth');
        return;
    }
    if (is_post()) {
        $password = isset($_POST['password']) ? (string)$_POST['password'] : '';
        $confirm = isset($_POST['password_confirm']) ? (string)$_POST['password_confirm'] : '';
        if (strlen($password) < 6) {
            $error = 'Choose a password with at least 6 characters.';
        } elseif ($password !== $confirm) {
            $error = 'The passwords do not match.';
        } else {
            db_exec('UPDATE users SET password_md5 = $1, failed_logins = 0 WHERE id = $2', array(md5($password), (int)$user['id']));
            audit('password_reset', null, $user['username']);
            flash('success', 'Your password has been changed. You can sign in with the new password now.');
            redirect('/login');
        }
    }
    render('auth/reset', array(
        'title' => 'Choose a new password',
        'invalid' => false,
        'error' => $error,
        'username' => $username,
        'token' => $token,
    ), 'auth');
}
