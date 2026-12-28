<?php
/**
 * Back office: administrator-only screens (users, settings, system tools).
 */

function admin_users()
{
    $user = require_admin();
    $role = (string)param('role');
    $q = trim((string)param('q'));
    $params = array();
    $where = 'TRUE';
    if (in_array($role, array('customer', 'staff', 'admin'), true)) {
        $params[] = $role;
        $where .= ' AND u.role = $' . count($params);
    } elseif ($role === '') {
        $role = 'team';
    }
    if ($role === 'team') {
        $where .= " AND u.role IN ('staff', 'admin')";
    }
    if ($q !== '') {
        $params[] = '%' . $q . '%';
        $n = count($params);
        $where .= ' AND (u.username ILIKE $' . $n . ' OR u.full_name ILIKE $' . $n . ' OR u.email ILIKE $' . $n . ')';
    }
    $total = (int)db_value('SELECT COUNT(*) FROM users u WHERE ' . $where, $params);
    $pg = paginate($total, param('page', 1), 25);
    $rows = db_all(
        'SELECT u.*, c.customer_no FROM users u LEFT JOIN customers c ON c.id = u.customer_id WHERE ' . $where
        . ' ORDER BY (u.role = \'customer\'), u.username LIMIT ' . $pg['per_page'] . ' OFFSET ' . $pg['offset'],
        $params
    );
    audit('admin_list_users');
    render('admin/users', array(
        'title' => 'Users',
        'nav' => 'users',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'role' => $role,
        'q' => $q,
    ), 'admin');
}

function admin_user_save()
{
    $admin = require_admin();
    if (!is_post()) {
        redirect('/admin/users');
    }
    $action = (string)param('action');
    $id = (int)param('id');

    if ($action === 'create') {
        $username = trim((string)param('username'));
        $password = (string)param('password');
        $role = in_array(param('role'), array('staff', 'admin'), true) ? param('role') : 'staff';
        if (!preg_match('/^[A-Za-z0-9._\-]{3,32}$/', $username) || strlen($password) < 6) {
            flash('error', 'Enter a username (3 to 32 characters) and a password of at least 6 characters.');
        } elseif (db_value('SELECT 1 FROM users WHERE username = $1', array($username))) {
            flash('error', 'That username is already in use.');
        } else {
            db()->insert('users', array(
                'username' => $username,
                'email' => trim((string)param('email')),
                'full_name' => trim((string)param('full_name')),
                'password_md5' => md5($password),
                'role' => $role,
                'api_key' => md5($username . ':' . APP_SECRET . ':' . time()),
                'is_active' => true,
            ));
            audit('admin_create_user', 'username=' . $username . ' role=' . $role);
            flash('success', 'User ' . $username . ' created.');
        }
    } elseif ($id) {
        $target = db_row('SELECT * FROM users WHERE id = $1', array($id));
        if (!$target) {
            flash('error', 'User not found.');
        } elseif ($action === 'role' && in_array(param('role'), array('customer', 'staff', 'admin'), true)) {
            db_exec('UPDATE users SET role = $1 WHERE id = $2', array(param('role'), $id));
            audit('admin_change_role', 'username=' . $target['username'] . ' role=' . $target['role'] . '->' . param('role'));
            flash('success', $target['username'] . ' is now ' . param('role') . '.');
        } elseif ($action === 'toggle') {
            if ((int)$target['id'] === (int)$admin['id']) {
                flash('error', 'You cannot deactivate your own account.');
            } else {
                $active = !pg_bool($target['is_active']);
                db_exec('UPDATE users SET is_active = $1 WHERE id = $2', array($active ? 't' : 'f', $id));
                audit('admin_toggle_user', 'username=' . $target['username'] . ' active=' . ($active ? 'yes' : 'no'));
                flash('success', $target['username'] . ($active ? ' reactivated.' : ' deactivated.'));
            }
        } elseif ($action === 'password' && strlen((string)param('password')) >= 6) {
            db_exec('UPDATE users SET password_md5 = $1, failed_logins = 0 WHERE id = $2', array(md5((string)param('password')), $id));
            audit('admin_reset_password', 'username=' . $target['username']);
            flash('success', 'Password updated for ' . $target['username'] . '.');
        } else {
            flash('error', 'Nothing was changed. Check the values and try again.');
        }
    }
    redirect('/admin/users');
}

function admin_settings()
{
    $user = require_admin();
    if (is_post() && isset($_POST['settings']) && is_array($_POST['settings'])) {
        $changed = array();
        foreach ($_POST['settings'] as $key => $value) {
            $n = db_exec('UPDATE settings SET value = $1 WHERE key = $2 AND value IS DISTINCT FROM $1', array((string)$value, (string)$key));
            if ($n > 0) {
                $changed[] = $key;
            }
        }
        audit('admin_update_settings', $changed ? 'keys=' . implode(',', $changed) : 'no changes');
        flash('success', $changed ? 'Saved ' . count($changed) . ' setting' . (count($changed) === 1 ? '' : 's') . '.' : 'No changes to save.');
        redirect('/admin/settings');
    }
    $rows = db_all('SELECT key, value FROM settings ORDER BY key');
    audit('admin_view_settings');
    render('admin/settings', array(
        'title' => 'Settings',
        'nav' => 'settings',
        'user' => $user,
        'rows' => $rows,
    ), 'admin');
}

function backup_files()
{
    $files = array();
    foreach (glob(APP_ROOT . '/storage/backups/*.csv') ?: array() as $path) {
        $files[] = array('name' => basename($path), 'size' => filesize($path), 'mtime' => filemtime($path));
    }
    usort($files, function ($a, $b) {
        return $b['mtime'] - $a['mtime'];
    });
    return $files;
}

function tools_page($user, $extra = array())
{
    render('admin/tools', array_merge(array(
        'title' => 'System tools',
        'nav' => 'tools',
        'user' => $user,
        'tab' => 'ping',
        'host' => '',
        'pingOutput' => null,
        'hook' => array('url' => '', 'method' => 'GET', 'headers' => '', 'body' => ''),
        'hookResult' => null,
        'backups' => backup_files(),
    ), $extra), 'admin');
}

function admin_tools()
{
    $user = require_admin();
    $tab = in_array(param('tab'), array('ping', 'webhook', 'backup'), true) ? param('tab') : 'ping';
    audit('admin_tools', 'tab=' . $tab);
    tools_page($user, array('tab' => $tab));
}

function admin_tools_ping()
{
    $user = require_admin();
    $host = (string)param('host');
    $output = null;
    if ($host !== '') {
        $output = shell_exec("ping -c 2 " . $host . " 2>&1");
        if ($output === null) {
            $output = '(no output)';
        }
        audit('admin_tools_ping', 'host=' . substr($host, 0, 300));
    }
    tools_page($user, array('tab' => 'ping', 'host' => $host, 'pingOutput' => $output));
}

function admin_tools_webhook()
{
    $user = require_admin();
    $hook = array(
        'url' => trim((string)param('url')),
        'method' => strtoupper(trim((string)param('method', 'GET'))),
        'headers' => (string)param('headers'),
        'body' => (string)param('body'),
    );
    $result = null;
    if ($hook['url'] !== '') {
        $headers = array();
        foreach (preg_split('/\r\n|\r|\n/', $hook['headers']) as $line) {
            if (trim($line) !== '') {
                $headers[] = trim($line);
            }
        }
        $ch = curl_init($hook['url']);
        curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
        curl_setopt($ch, CURLOPT_HEADER, true);
        curl_setopt($ch, CURLOPT_FOLLOWLOCATION, true);
        curl_setopt($ch, CURLOPT_MAXREDIRS, 5);
        curl_setopt($ch, CURLOPT_CONNECTTIMEOUT, 5);
        curl_setopt($ch, CURLOPT_TIMEOUT, 15);
        curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);
        curl_setopt($ch, CURLOPT_SSL_VERIFYHOST, 0);
        curl_setopt($ch, CURLOPT_USERAGENT, 'PortalIntegrationTester/' . APP_VERSION);
        if ($hook['method'] !== '' && $hook['method'] !== 'GET') {
            curl_setopt($ch, CURLOPT_CUSTOMREQUEST, $hook['method']);
        }
        if ($hook['body'] !== '') {
            curl_setopt($ch, CURLOPT_POSTFIELDS, $hook['body']);
        }
        if ($headers) {
            curl_setopt($ch, CURLOPT_HTTPHEADER, $headers);
        }
        $start = microtime(true);
        $raw = curl_exec($ch);
        $result = array(
            'ok' => $raw !== false,
            'error' => $raw === false ? curl_error($ch) : '',
            'status' => (int)curl_getinfo($ch, CURLINFO_HTTP_CODE),
            'url' => (string)curl_getinfo($ch, CURLINFO_EFFECTIVE_URL),
            'ip' => (string)curl_getinfo($ch, CURLINFO_PRIMARY_IP),
            'ms' => round((microtime(true) - $start) * 1000),
            'headers' => '',
            'body' => '',
        );
        if ($raw !== false) {
            $headerSize = (int)curl_getinfo($ch, CURLINFO_HEADER_SIZE);
            $result['headers'] = trim(substr($raw, 0, $headerSize));
            $result['body'] = (string)substr($raw, $headerSize);
        }
        curl_close($ch);
        audit('admin_tools_webhook', 'method=' . $hook['method'] . ' url=' . substr($hook['url'], 0, 300) . ' status=' . $result['status']);
    }
    tools_page($user, array('tab' => 'webhook', 'hook' => $hook, 'hookResult' => $result));
}

function admin_tools_backup()
{
    $user = require_admin();
    if (is_post()) {
        $name = 'customers-' . date('Ymd-His') . '.csv';
        $path = APP_ROOT . '/storage/backups/' . $name;
        $rows = db_all(
            'SELECT c.id, c.customer_no, c.type, c.display_name, c.email, c.phone, c.street, c.city, c.state, c.zip, c.dob, c.tax_id,
                    c.extra::text AS extra, c.notes, c.created_at, p.brand AS card_brand, p.card_number, p.exp AS card_exp
               FROM customers c LEFT JOIN payment_methods p ON p.customer_id = c.id ORDER BY c.id'
        );
        $out = @fopen($path, 'w');
        if (!$out) {
            flash('error', 'The backup directory is not writable.');
        } else {
            if ($rows) {
                fputcsv($out, array_keys($rows[0]));
            }
            foreach ($rows as $row) {
                fputcsv($out, $row);
            }
            fclose($out);
            audit('admin_backup', 'file=' . $name . ' rows=' . count($rows));
            flash('success', 'Backup written to storage/backups/' . $name . ' (' . count($rows) . ' rows).');
        }
        redirect('/admin/tools?tab=backup');
    }
    tools_page($user, array('tab' => 'backup'));
}

function admin_tools_backup_download()
{
    require_admin();
    $name = basename((string)param('file'));
    $path = APP_ROOT . '/storage/backups/' . $name;
    if ($name === '' || !preg_match('/\.csv$/', $name) || !is_file($path)) {
        not_found('That backup file does not exist.');
    }
    audit('admin_backup_download', 'file=' . $name);
    header('Content-Type: text/csv');
    header('Content-Length: ' . filesize($path));
    header('Content-Disposition: attachment; filename="' . $name . '"');
    readfile($path);
}
