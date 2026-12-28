<?php
/**
 * Customer landing page and global search.
 */

function dashboard_index()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $customer = customer_by_id($cid);
    if (!$customer) {
        fail_page(404, 'Record not found', 'We could not find the ' . vocab('customer') . ' record linked to this sign-in.');
    }

    $recordCounts = array();
    foreach (db_all('SELECT kind, status, COUNT(*) AS n FROM records WHERE customer_id = $1 GROUP BY kind, status', array($cid)) as $row) {
        $recordCounts[$row['kind']][$row['status']] = (int)$row['n'];
    }
    $balance = db_row(
        "SELECT COALESCE(SUM(total), 0) AS due, COUNT(*) AS n, SUM(CASE WHEN status = 'Overdue' THEN 1 ELSE 0 END) AS overdue
           FROM invoices WHERE customer_id = $1 AND status IN ('Open', 'Overdue')",
        array($cid)
    );
    $unread = (int)db_value('SELECT COUNT(*) FROM messages WHERE customer_id = $1 AND from_staff AND NOT is_read', array($cid));
    $documentCount = (int)db_value('SELECT COUNT(*) FROM documents WHERE customer_id = $1', array($cid));

    $recentRecords = db_all("SELECT * FROM records WHERE customer_id = $1 AND kind = 'primary' ORDER BY created_at DESC LIMIT 5", array($cid));
    foreach ($recentRecords as $i => $r) {
        $recentRecords[$i]['data'] = json_field($r['data']);
    }
    $openInvoices = db_all(
        "SELECT * FROM invoices WHERE customer_id = $1 AND status IN ('Open', 'Overdue') ORDER BY due ASC LIMIT 4",
        array($cid)
    );
    $recentDocuments = db_all('SELECT * FROM documents WHERE customer_id = $1 ORDER BY uploaded_at DESC LIMIT 4', array($cid));
    $recentMessages = db_all('SELECT * FROM messages WHERE customer_id = $1 ORDER BY created_at DESC LIMIT 3', array($cid));
    $activity = db_all('SELECT action, detail, ip, created_at FROM audit_log WHERE username = $1 ORDER BY created_at DESC LIMIT 6',
        array($user['username']));

    audit('view_dashboard');
    render('customer/dashboard', array(
        'title' => 'Overview',
        'nav' => 'dashboard',
        'user' => $user,
        'customer' => $customer,
        'recordCounts' => $recordCounts,
        'balance' => $balance,
        'unread' => $unread,
        'documentCount' => $documentCount,
        'recentRecords' => $recentRecords,
        'openInvoices' => $openInvoices,
        'recentDocuments' => $recentDocuments,
        'recentMessages' => $recentMessages,
        'activity' => $activity,
    ));
}

function search_index()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $q = isset($_GET['q']) ? (string)$_GET['q'] : '';
    $sections = array();
    $total = 0;

    if (trim($q) !== '') {
        $queries = array(
            'records' => "SELECT id, ref AS title, data::text AS detail, status, created_at::text AS dated FROM records WHERE customer_id = $cid AND (ref ILIKE '%$q%' OR status ILIKE '%$q%' OR data::text ILIKE '%$q%') ORDER BY created_at DESC LIMIT 50",
            'invoices' => "SELECT id, invoice_no AS title, COALESCE(memo, 'Total ' || total::text) AS detail, status, issued::text AS dated FROM invoices WHERE customer_id = $cid AND (invoice_no ILIKE '%$q%' OR status ILIKE '%$q%' OR memo ILIKE '%$q%') ORDER BY issued DESC LIMIT 50",
            'documents' => "SELECT id, filename AS title, doc_type AS detail, '' AS status, uploaded_at::text AS dated FROM documents WHERE customer_id = $cid AND (filename ILIKE '%$q%' OR doc_type ILIKE '%$q%') ORDER BY uploaded_at DESC LIMIT 50",
            'messages' => "SELECT thread_id AS id, subject AS title, body AS detail, sender_name AS status, created_at::text AS dated FROM messages WHERE customer_id = $cid AND (subject ILIKE '%$q%' OR body ILIKE '%$q%') ORDER BY created_at DESC LIMIT 50",
        );
        foreach ($queries as $name => $sql) {
            $result = db()->query($sql);
            $section = array('rows' => array(), 'error' => '');
            if ($result === false) {
                $section['error'] = APP_DEBUG ? db()->error : 'This section could not be searched.';
            } else {
                $section['rows'] = db()->fetchAll($result);
                $total += count($section['rows']);
            }
            $sections[$name] = $section;
        }
        audit('search', 'q=' . substr($q, 0, 300));
    }

    render('customer/search', array(
        'title' => 'Search',
        'nav' => 'search',
        'user' => $user,
        'q' => $q,
        'sections' => $sections,
        'total' => $total,
    ));
}
