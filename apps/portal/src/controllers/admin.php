<?php
/**
 * Back office: day-to-day staff screens.
 */
require_once APP_ROOT . '/src/controllers/messages.php';

function admin_month_keys($count)
{
    $keys = array();
    $cursor = strtotime(date('Y-m-01'));
    for ($i = $count - 1; $i >= 0; $i--) {
        $keys[] = date('Y-m', strtotime('-' . $i . ' months', $cursor));
    }
    return $keys;
}

function admin_dashboard_charts()
{
    $cache = new FragmentCache('admin_dashboard_charts', 60);
    if ($cache->fresh()) {
        return $cache->read();
    }

    $months = admin_month_keys(6);
    $billed = array_fill_keys($months, 0.0);
    $collected = array_fill_keys($months, 0.0);
    foreach (db_all("SELECT to_char(issued, 'YYYY-MM') AS m, SUM(total) AS amount FROM invoices
                      WHERE issued >= date_trunc('month', now()) - interval '5 months' GROUP BY 1") as $row) {
        if (isset($billed[$row['m']])) {
            $billed[$row['m']] = (float)$row['amount'];
        }
    }
    foreach (db_all("SELECT to_char(paid_at, 'YYYY-MM') AS m, SUM(total) AS amount FROM invoices
                      WHERE paid_at >= date_trunc('month', now()) - interval '5 months' GROUP BY 1") as $row) {
        if (isset($collected[$row['m']])) {
            $collected[$row['m']] = (float)$row['amount'];
        }
    }
    $monthLabels = array();
    foreach ($months as $m) {
        $monthLabels[] = date('M', strtotime($m . '-01'));
    }

    $days = array();
    for ($i = 13; $i >= 0; $i--) {
        $days[] = date('Y-m-d', strtotime('-' . $i . ' days'));
    }
    $ok = array_fill_keys($days, 0);
    $failed = array_fill_keys($days, 0);
    foreach (db_all("SELECT to_char(created_at, 'YYYY-MM-DD') AS d, action, COUNT(*) AS n FROM audit_log
                      WHERE action IN ('login', 'login_failed') AND created_at >= current_date - 13 GROUP BY 1, 2") as $row) {
        if ($row['action'] === 'login' && isset($ok[$row['d']])) {
            $ok[$row['d']] = (int)$row['n'];
        } elseif ($row['action'] === 'login_failed' && isset($failed[$row['d']])) {
            $failed[$row['d']] = (int)$row['n'];
        }
    }
    $dayLabels = array();
    foreach ($days as $d) {
        $dayLabels[] = date('M j', strtotime($d));
    }

    $statusCounts = array();
    foreach (record_statuses('primary') as $status) {
        $statusCounts[$status] = 0;
    }
    foreach (db_all("SELECT status, COUNT(*) AS n FROM records WHERE kind = 'primary' GROUP BY status") as $row) {
        $statusCounts[$row['status']] = (int)$row['n'];
    }

    $html = view_fragment('admin/_charts', array(
        'billing' => chart_bars($monthLabels, array('Billed' => array_values($billed), 'Collected' => array_values($collected)), '$'),
        'signins' => chart_lines($dayLabels, array('Sign-ins' => array_values($ok), 'Failed attempts' => array_values($failed))),
        'statuses' => chart_donut($statusCounts, vocab('record', true)),
    ));
    return $cache->put($html);
}

function admin_dashboard()
{
    $user = require_staff();
    $stats = array(
        'customers' => (int)db_value('SELECT COUNT(*) FROM customers'),
        'customers_new' => (int)db_value("SELECT COUNT(*) FROM customers WHERE created_at > now() - interval '30 days'"),
        'records' => (int)db_value("SELECT COUNT(*) FROM records WHERE kind = 'primary'"),
        'records_recent' => (int)db_value("SELECT COUNT(*) FROM records WHERE kind = 'primary' AND created_at > now() - interval '30 days'"),
        'outstanding' => (float)db_value("SELECT COALESCE(SUM(total), 0) FROM invoices WHERE status IN ('Open', 'Overdue')"),
        'overdue' => (int)db_value("SELECT COUNT(*) FROM invoices WHERE status = 'Overdue'"),
        'unread' => (int)db_value('SELECT COUNT(*) FROM messages WHERE NOT from_staff AND NOT is_read'),
        'documents' => (int)db_value("SELECT COUNT(*) FROM documents WHERE uploaded_at > now() - interval '30 days'"),
        'logins' => (int)db_value('SELECT COUNT(*) FROM users WHERE customer_id IS NOT NULL'),
    );
    $recentAudit = db_all('SELECT * FROM audit_log ORDER BY created_at DESC, id DESC LIMIT 8');
    $inbox = message_threads(null, true, 5);
    $overdue = db_all(
        "SELECT i.*, c.display_name FROM invoices i JOIN customers c ON c.id = i.customer_id
          WHERE i.status = 'Overdue' ORDER BY i.due ASC LIMIT 6"
    );

    audit('admin_dashboard');
    render('admin/dashboard', array(
        'title' => 'Overview',
        'nav' => 'dashboard',
        'user' => $user,
        'stats' => $stats,
        'charts' => admin_dashboard_charts(),
        'recentAudit' => $recentAudit,
        'inbox' => $inbox,
        'overdue' => $overdue,
    ), 'admin');
}

function admin_customers()
{
    $user = require_staff();
    $q = trim((string)param('q'));
    $params = array();
    $where = '';
    if ($q !== '') {
        $params[] = '%' . $q . '%';
        $where = 'WHERE c.display_name ILIKE $1 OR c.customer_no ILIKE $1 OR c.email ILIKE $1 OR c.phone ILIKE $1 OR c.tax_id ILIKE $1 OR c.city ILIKE $1';
    }
    $total = (int)db_value('SELECT COUNT(*) FROM customers c ' . $where, $params);
    $pg = paginate($total, param('page', 1), max(25, per_page()));
    $rows = db_all(
        'SELECT c.*, u.username, u.last_login,
                (SELECT COUNT(*) FROM records r WHERE r.customer_id = c.id) AS record_count,
                (SELECT COALESCE(SUM(total), 0) FROM invoices i WHERE i.customer_id = c.id AND i.status <> \'Paid\') AS balance
           FROM customers c LEFT JOIN users u ON u.customer_id = c.id ' . $where
        . ' ORDER BY c.id DESC LIMIT ' . $pg['per_page'] . ' OFFSET ' . $pg['offset'],
        $params
    );
    audit('admin_list_customers', $q !== '' ? 'q=' . substr($q, 0, 200) : null);
    render('admin/customers', array(
        'title' => vocab_uc('customer', true),
        'nav' => 'customers',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'q' => $q,
    ), 'admin');
}

function admin_customer_view()
{
    $user = require_staff();
    $id = (int)param('id');
    $customer = customer_by_id($id);
    if (!$customer) {
        not_found('That ' . vocab('customer') . ' could not be found.');
    }
    $records = db_all('SELECT * FROM records WHERE customer_id = $1 ORDER BY created_at DESC LIMIT 50', array($id));
    foreach ($records as $i => $r) {
        $records[$i]['data'] = json_field($r['data']);
    }
    audit('admin_view_customer', 'customer_id=' . $id . ' customer_no=' . $customer['customer_no']);
    render('admin/customer_view', array(
        'title' => strip_tags($customer['display_name']),
        'nav' => 'customers',
        'user' => $user,
        'customer' => $customer,
        'login' => db_row('SELECT * FROM users WHERE customer_id = $1 ORDER BY id LIMIT 1', array($id)),
        'cards' => db_all('SELECT * FROM payment_methods WHERE customer_id = $1 ORDER BY id DESC', array($id)),
        'records' => $records,
        'invoices' => db_all('SELECT * FROM invoices WHERE customer_id = $1 ORDER BY issued DESC LIMIT 50', array($id)),
        'documents' => db_all('SELECT * FROM documents WHERE customer_id = $1 ORDER BY uploaded_at DESC', array($id)),
        'threads' => message_threads($id),
    ), 'admin');
}

function admin_customer_notes()
{
    require_staff();
    $id = (int)param('id');
    if (is_post()) {
        db_exec('UPDATE customers SET notes = $1 WHERE id = $2', array((string)param('notes'), $id));
        audit('admin_update_notes', 'customer_id=' . $id);
        flash('success', 'Notes saved.');
    }
    redirect(url('/admin/customers/view', array('id' => $id)));
}

function admin_customers_export()
{
    $fields = customer_fields();
    $rows = db_all(
        'SELECT c.*, p.brand AS card_brand, p.card_number, p.exp AS card_exp, p.billing_zip, u.username
           FROM customers c
           LEFT JOIN payment_methods p ON p.customer_id = c.id
           LEFT JOIN users u ON u.customer_id = c.id
          ORDER BY c.id'
    );
    audit('export_customers', 'rows=' . count($rows) . ' format=csv');

    header('Content-Type: text/csv; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . vocab('customer', true) . '-export-' . date('Ymd') . '.csv"');
    $out = fopen('php://output', 'w');
    $head = array(site('profile.portal.customer.id_label', 'Customer no.'), 'Name', 'Type', 'Email', 'Phone', 'Street', 'City', 'State',
        'ZIP', 'Date of birth', 'Tax ID');
    foreach ($fields as $f) {
        $head[] = $f['label'];
    }
    $head = array_merge($head, array('Portal username', 'Card brand', 'Card number', 'Card expiry', 'Billing ZIP', 'Notes', 'Created'));
    fputcsv($out, $head);
    foreach ($rows as $row) {
        $extra = json_field($row['extra']);
        $line = array($row['customer_no'], $row['display_name'], $row['type'], $row['email'], $row['phone'], $row['street'],
            $row['city'], $row['state'], $row['zip'], $row['dob'], $row['tax_id']);
        foreach ($fields as $f) {
            $line[] = isset($extra[$f['key']]) ? (is_array($extra[$f['key']]) ? json_encode($extra[$f['key']]) : $extra[$f['key']]) : '';
        }
        $line = array_merge($line, array($row['username'], $row['card_brand'], $row['card_number'], $row['card_exp'],
            $row['billing_zip'], $row['notes'], $row['created_at']));
        fputcsv($out, $line);
    }
    fclose($out);
}

function admin_records()
{
    $user = require_staff();
    $kind = param('kind') === 'secondary' && has_secondary() ? 'secondary' : 'primary';
    $status = (string)param('status');
    $q = trim((string)param('q'));

    $params = array($kind);
    $where = 'r.kind = $1';
    if ($status !== '') {
        $params[] = $status;
        $where .= ' AND r.status = $' . count($params);
    }
    if ($q !== '') {
        $params[] = '%' . $q . '%';
        $n = count($params);
        $where .= ' AND (r.ref ILIKE $' . $n . ' OR c.display_name ILIKE $' . $n . ' OR c.customer_no ILIKE $' . $n . ' OR r.data::text ILIKE $' . $n . ')';
    }
    $total = (int)db_value('SELECT COUNT(*) FROM records r JOIN customers c ON c.id = r.customer_id WHERE ' . $where, $params);
    $pg = paginate($total, param('page', 1), max(25, per_page()));
    $rows = db_all(
        'SELECT r.*, c.display_name, c.customer_no FROM records r JOIN customers c ON c.id = r.customer_id WHERE ' . $where
        . ' ORDER BY r.created_at DESC LIMIT ' . $pg['per_page'] . ' OFFSET ' . $pg['offset'],
        $params
    );
    foreach ($rows as $i => $r) {
        $rows[$i]['data'] = json_field($r['data']);
    }
    audit('admin_list_records', 'kind=' . $kind);
    render('admin/records', array(
        'title' => vocab_uc(kind_entity($kind), true),
        'nav' => $kind === 'secondary' ? 'secondary' : 'records',
        'user' => $user,
        'kind' => $kind,
        'entity' => kind_entity($kind),
        'rows' => $rows,
        'pg' => $pg,
        'status' => $status,
        'q' => $q,
    ), 'admin');
}

function admin_record_status()
{
    require_staff();
    $id = (int)param('id');
    $status = trim((string)param('status'));
    if (is_post() && $id && $status !== '') {
        $record = db_row('SELECT * FROM records WHERE id = $1', array($id));
        if ($record) {
            db_exec('UPDATE records SET status = $1 WHERE id = $2', array($status, $id));
            audit('admin_update_record', 'record_id=' . $id . ' ref=' . $record['ref'] . ' status=' . $record['status'] . '->' . $status);
            flash('success', $record['ref'] . ' is now marked ' . $status . '.');
        }
    }
    $back = isset($_SERVER['HTTP_REFERER']) ? $_SERVER['HTTP_REFERER'] : '/admin/records';
    redirect($back);
}

function admin_invoices()
{
    $user = require_staff();
    $status = (string)param('status');
    $q = trim((string)param('q'));
    $params = array();
    $where = 'TRUE';
    if (in_array($status, array('Open', 'Overdue', 'Paid'), true)) {
        $params[] = $status;
        $where .= ' AND i.status = $' . count($params);
    }
    if ($q !== '') {
        $params[] = '%' . $q . '%';
        $n = count($params);
        $where .= ' AND (i.invoice_no ILIKE $' . $n . ' OR c.display_name ILIKE $' . $n . ' OR c.customer_no ILIKE $' . $n . ')';
    }
    $total = (int)db_value('SELECT COUNT(*) FROM invoices i JOIN customers c ON c.id = i.customer_id WHERE ' . $where, $params);
    $pg = paginate($total, param('page', 1), max(25, per_page()));
    $rows = db_all(
        'SELECT i.*, c.display_name, c.customer_no FROM invoices i JOIN customers c ON c.id = i.customer_id WHERE ' . $where
        . ' ORDER BY i.issued DESC, i.id DESC LIMIT ' . $pg['per_page'] . ' OFFSET ' . $pg['offset'],
        $params
    );
    $totals = db_row(
        "SELECT COALESCE(SUM(CASE WHEN status = 'Open' THEN total END), 0) AS open,
                COALESCE(SUM(CASE WHEN status = 'Overdue' THEN total END), 0) AS overdue,
                COALESCE(SUM(CASE WHEN status = 'Paid' AND paid_at > now() - interval '30 days' THEN total END), 0) AS paid_30
           FROM invoices"
    );
    audit('admin_list_invoices');
    render('admin/invoices', array(
        'title' => vocab_uc('invoice', true),
        'nav' => 'invoices',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'status' => $status,
        'q' => $q,
        'totals' => $totals,
    ), 'admin');
}

function admin_invoice_view()
{
    $user = require_staff();
    require_once APP_ROOT . '/src/controllers/invoices.php';
    $bundle = invoice_bundle(param('id'));
    if (is_post() && param('action') === 'mark_paid' && $bundle['invoice']['status'] !== 'Paid') {
        db_exec("UPDATE invoices SET status = 'Paid', paid_at = now(), memo = $1 WHERE id = $2",
            array('Marked paid by ' . $user['username'], (int)$bundle['invoice']['id']));
        audit('admin_mark_paid', 'invoice_id=' . $bundle['invoice']['id']);
        flash('success', $bundle['invoice']['invoice_no'] . ' marked as paid.');
        redirect(url('/admin/invoices/view', array('id' => $bundle['invoice']['id'])));
    }
    audit('admin_view_invoice', 'invoice_id=' . $bundle['invoice']['id']);
    render('admin/invoice_view', array_merge($bundle, array(
        'title' => vocab_uc('invoice') . ' ' . $bundle['invoice']['invoice_no'],
        'nav' => 'invoices',
        'user' => $user,
    )), 'admin');
}

function admin_messages()
{
    $user = require_staff();
    $onlyUnread = param('filter') === 'unread';
    $total = (int)db_value('SELECT COUNT(DISTINCT thread_id) FROM messages' . ($onlyUnread ? ' WHERE NOT from_staff AND NOT is_read' : ''));
    $pg = paginate($total, param('page', 1), 25);
    $threads = message_threads(null, $onlyUnread, $pg['per_page'], $pg['offset']);
    audit('admin_list_messages');
    render('admin/messages', array(
        'title' => 'Message inbox',
        'nav' => 'messages',
        'user' => $user,
        'threads' => $threads,
        'pg' => $pg,
        'onlyUnread' => $onlyUnread,
    ), 'admin');
}

function admin_message_thread()
{
    $user = require_staff();
    $threadId = (int)param('id');
    $messages = db_all('SELECT * FROM messages WHERE thread_id = $1 ORDER BY created_at, id', array($threadId));
    if (!$messages) {
        not_found('That conversation could not be found.');
    }
    db_exec('UPDATE messages SET is_read = TRUE WHERE thread_id = $1 AND NOT from_staff', array($threadId));
    audit('admin_view_thread', 'thread_id=' . $threadId);
    render('admin/thread', array(
        'title' => 'Conversation',
        'nav' => 'messages',
        'user' => $user,
        'messages' => $messages,
        'threadId' => $threadId,
        'customer' => customer_by_id($messages[0]['customer_id']),
    ), 'admin');
}

function admin_message_reply()
{
    $user = require_staff();
    $threadId = (int)param('thread_id');
    $body = (string)param('body');
    $first = db_row('SELECT * FROM messages WHERE thread_id = $1 ORDER BY id LIMIT 1', array($threadId));
    if (!is_post() || !$first) {
        redirect('/admin/messages');
    }
    if (trim($body) === '') {
        flash('error', 'Please type a reply before sending.');
    } else {
        $subject = stripos($first['subject'], 're:') === 0 ? $first['subject'] : 'Re: ' . $first['subject'];
        db()->insert('messages', array(
            'thread_id' => $threadId,
            'customer_id' => (int)$first['customer_id'],
            'sender_name' => $user['full_name'] ? $user['full_name'] : $user['username'],
            'from_staff' => true,
            'subject' => $subject,
            'body' => $body,
            'is_read' => false,
        ));
        audit('admin_reply_message', 'thread_id=' . $threadId . ' customer_id=' . $first['customer_id']);
        flash('success', 'Reply sent.');
    }
    redirect(url('/admin/messages/thread', array('id' => $threadId)));
}

function admin_documents()
{
    $user = require_staff();
    $type = (string)param('type');
    $params = array();
    $where = '';
    if ($type !== '') {
        $params[] = $type;
        $where = 'WHERE d.doc_type = $1';
    }
    $total = (int)db_value('SELECT COUNT(*) FROM documents d ' . $where, $params);
    $pg = paginate($total, param('page', 1), max(25, per_page()));
    $rows = db_all(
        'SELECT d.*, c.display_name, c.customer_no, u.username AS uploader FROM documents d
           JOIN customers c ON c.id = d.customer_id LEFT JOIN users u ON u.id = d.uploaded_by ' . $where
        . ' ORDER BY d.uploaded_at DESC LIMIT ' . $pg['per_page'] . ' OFFSET ' . $pg['offset'],
        $params
    );
    audit('admin_list_documents');
    render('admin/documents', array(
        'title' => 'Document review',
        'nav' => 'documents',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'type' => $type,
        'types' => site('profile.portal.document_types', array()),
    ), 'admin');
}

function admin_audit()
{
    $user = require_staff();
    $username = trim((string)param('user'));
    $action = trim((string)param('action'));
    $params = array();
    $where = 'TRUE';
    if ($username !== '') {
        $params[] = $username;
        $where .= ' AND username = $' . count($params);
    }
    if ($action !== '') {
        $params[] = $action;
        $where .= ' AND action = $' . count($params);
    }
    $total = (int)db_value('SELECT COUNT(*) FROM audit_log WHERE ' . $where, $params);
    $pg = paginate($total, param('page', 1), 50);
    $rows = db_all('SELECT * FROM audit_log WHERE ' . $where . ' ORDER BY created_at DESC, id DESC LIMIT ' . $pg['per_page']
        . ' OFFSET ' . $pg['offset'], $params);
    $actions = db_all('SELECT action, COUNT(*) AS n FROM audit_log GROUP BY action ORDER BY action');
    audit('admin_view_audit');
    render('admin/audit', array(
        'title' => 'Audit log',
        'nav' => 'audit',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'filterUser' => $username,
        'filterAction' => $action,
        'actions' => $actions,
    ), 'admin');
}
