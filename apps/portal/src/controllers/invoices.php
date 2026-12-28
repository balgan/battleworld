<?php
/**
 * Invoices, online payment and the stored payment method.
 */

function invoices_index()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];

    $sort = isset($_GET['sort']) && $_GET['sort'] !== '' ? $_GET['sort'] : 'issued';
    $order = isset($_GET['order']) && $_GET['order'] !== '' ? $_GET['order'] : 'desc';
    $status = isset($_GET['status']) ? (string)$_GET['status'] : '';

    $where = 'customer_id = ' . $cid;
    if (in_array($status, array('Open', 'Overdue', 'Paid'), true)) {
        $where .= " AND status = '" . $status . "'";
    }

    $total = (int)db_value('SELECT COUNT(*) FROM invoices WHERE ' . $where);
    $pg = paginate($total, param('page', 1), per_page());
    $rows = db_select(
        "SELECT id, invoice_no, issued, due, status, total, paid_at FROM invoices WHERE " . $where
        . " ORDER BY " . $sort . " " . $order . " LIMIT " . $pg['per_page'] . " OFFSET " . $pg['offset']
    );
    $summary = db_row(
        "SELECT COALESCE(SUM(CASE WHEN status IN ('Open', 'Overdue') THEN total END), 0) AS due,
                COALESCE(SUM(CASE WHEN status = 'Overdue' THEN total END), 0) AS overdue,
                COALESCE(SUM(CASE WHEN status = 'Paid' AND paid_at > now() - interval '365 days' THEN total END), 0) AS paid_year
           FROM invoices WHERE customer_id = $1",
        array($cid)
    );

    audit('list_invoices', 'sort=' . substr($sort, 0, 200));
    render('customer/invoices', array(
        'title' => vocab_uc('invoice', true),
        'nav' => 'invoices',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'sort' => $sort,
        'order' => $order,
        'status' => $status,
        'summary' => $summary,
    ));
}

function invoice_bundle($id)
{
    $invoice = db_row('SELECT * FROM invoices WHERE id = $1', array((int)$id));
    if (!$invoice) {
        not_found('That ' . vocab('invoice') . ' could not be found.');
    }
    return array(
        'invoice' => $invoice,
        'items' => db_all('SELECT * FROM invoice_items WHERE invoice_id = $1 ORDER BY id', array((int)$invoice['id'])),
        'owner' => customer_by_id($invoice['customer_id']),
        'card' => db_row('SELECT * FROM payment_methods WHERE customer_id = $1 ORDER BY id DESC LIMIT 1', array((int)$invoice['customer_id'])),
    );
}

function invoices_view()
{
    $user = require_login();
    $bundle = invoice_bundle(param('id'));
    audit('view_invoice', 'invoice_id=' . $bundle['invoice']['id'] . ' invoice_no=' . $bundle['invoice']['invoice_no']);
    render('customer/invoice_view', array_merge($bundle, array(
        'title' => vocab_uc('invoice') . ' ' . $bundle['invoice']['invoice_no'],
        'nav' => 'invoices',
        'user' => $user,
    )), layout_for($user));
}

function invoices_print()
{
    $user = require_login();
    $bundle = invoice_bundle(param('id'));
    audit('print_invoice', 'invoice_id=' . $bundle['invoice']['id'] . ' invoice_no=' . $bundle['invoice']['invoice_no']);
    render('customer/invoice_print', array_merge($bundle, array(
        'title' => vocab_uc('invoice') . ' ' . $bundle['invoice']['invoice_no'],
        'user' => $user,
    )), 'bare');
}

function invoices_pay()
{
    $user = require_login();
    $id = (int)param('id');
    if (!is_post()) {
        redirect(url('/invoices/view', array('id' => $id)));
    }
    $bundle = invoice_bundle($id);
    $invoice = $bundle['invoice'];
    if ($invoice['status'] === 'Paid') {
        flash('info', 'This ' . vocab('invoice') . ' has already been paid.');
    } elseif (!$bundle['card']) {
        flash('error', 'Add a payment method before paying online.');
        redirect('/billing/payment-method?return=' . $id);
    } else {
        $reference = 'PMT-' . strtoupper(substr(md5($invoice['invoice_no'] . microtime()), 0, 10));
        db_exec("UPDATE invoices SET status = 'Paid', paid_at = now(), memo = $1 WHERE id = $2",
            array('Paid online, ' . $bundle['card']['brand'] . ' ending ' . $bundle['card']['last4'] . ', ref ' . $reference, $id));
        audit('pay_invoice', 'invoice_id=' . $id . ' amount=' . $invoice['total'] . ' card=' . $bundle['card']['last4'] . ' ref=' . $reference);
        flash('success', 'Payment of ' . money($invoice['total']) . ' received. Confirmation ' . $reference . '.');
    }
    redirect(url('/invoices/view', array('id' => $id)));
}

function payment_method()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $errors = array();

    if (is_post()) {
        if (param('action') === 'remove') {
            db_exec('DELETE FROM payment_methods WHERE customer_id = $1', array($cid));
            audit('remove_payment_method');
            flash('success', 'Your saved card has been removed.');
            redirect('/billing/payment-method');
        }
        $number = preg_replace('/[\s\-]/', '', (string)param('card_number'));
        $exp = trim((string)param('exp'));
        $zip = trim((string)param('billing_zip'));
        if (!preg_match('/^\d{13,19}$/', $number)) {
            $errors[] = 'Enter the card number without letters or symbols.';
        }
        if (!preg_match('#^(0[1-9]|1[0-2])/\d{2}$#', $exp)) {
            $errors[] = 'Enter the expiry date as MM/YY.';
        }
        if (!$errors) {
            db_exec('DELETE FROM payment_methods WHERE customer_id = $1', array($cid));
            db()->insert('payment_methods', array(
                'customer_id' => $cid,
                'brand' => card_brand($number),
                'card_number' => $number,
                'last4' => substr($number, -4),
                'exp' => $exp,
                'billing_zip' => $zip,
            ));
            audit('update_payment_method', 'brand=' . card_brand($number) . ' last4=' . substr($number, -4));
            flash('success', 'Your payment method has been saved.');
            $return = (int)param('return');
            redirect($return ? url('/invoices/view', array('id' => $return)) : '/billing/payment-method');
        }
    }

    $card = db_row('SELECT * FROM payment_methods WHERE customer_id = $1 ORDER BY id DESC LIMIT 1', array($cid));
    audit('view_payment_method');
    render('customer/payment_method', array(
        'title' => 'Payment method',
        'nav' => 'invoices',
        'user' => $user,
        'card' => $card,
        'errors' => $errors,
        'return' => (int)param('return'),
    ));
}
