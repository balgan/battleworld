<?php
/**
 * Customer records (primary and secondary kinds share one table).
 */

function records_index()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $kind = param('kind') === 'secondary' && has_secondary() ? 'secondary' : 'primary';
    $entity = kind_entity($kind);

    $sort = isset($_GET['sort']) && $_GET['sort'] !== '' ? $_GET['sort'] : 'created_at';
    $order = isset($_GET['order']) && $_GET['order'] !== '' ? $_GET['order'] : 'desc';
    $status = isset($_GET['status']) ? (string)$_GET['status'] : '';

    $where = "customer_id = " . $cid . " AND kind = '" . $kind . "'";
    if ($status !== '' && in_array($status, record_statuses($kind), true)) {
        $where .= " AND status = '" . pg_escape_string(db()->connect(), $status) . "'";
    }

    $total = (int)db_value('SELECT COUNT(*) FROM records WHERE ' . $where);
    $pg = paginate($total, param('page', 1), per_page());
    $rows = db_select(
        "SELECT id, ref, status, data, created_at FROM records WHERE " . $where
        . " ORDER BY " . $sort . " " . $order . " LIMIT " . $pg['per_page'] . " OFFSET " . $pg['offset']
    );
    foreach ($rows as $i => $row) {
        $rows[$i]['data'] = isset($row['data']) ? json_field($row['data']) : array();
    }

    audit('list_records', 'kind=' . $kind . ' sort=' . substr($sort, 0, 200));
    render('customer/records', array(
        'title' => vocab_uc($entity, true),
        'nav' => $kind === 'secondary' ? 'secondary' : 'records',
        'user' => $user,
        'kind' => $kind,
        'entity' => $entity,
        'rows' => $rows,
        'pg' => $pg,
        'sort' => $sort,
        'order' => $order,
        'status' => $status,
    ));
}

function records_view()
{
    $user = require_login();
    $id = (int)param('id');
    $record = db_row('SELECT * FROM records WHERE id = $1', array($id));
    if (!$record) {
        not_found('That record could not be found.');
    }
    $record['data'] = json_field($record['data']);
    $kind = $record['kind'] === 'secondary' ? 'secondary' : 'primary';
    $owner = customer_by_id($record['customer_id']);

    audit('view_record', 'record_id=' . $id . ' ref=' . $record['ref']);
    render('customer/record_view', array(
        'title' => vocab_uc(kind_entity($kind)) . ' ' . $record['ref'],
        'nav' => $kind === 'secondary' ? 'secondary' : 'records',
        'user' => $user,
        'record' => $record,
        'kind' => $kind,
        'entity' => kind_entity($kind),
        'owner' => $owner,
    ), layout_for($user));
}
