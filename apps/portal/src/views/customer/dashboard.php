<?php
$primaryCounts = isset($recordCounts['primary']) ? $recordCounts['primary'] : array();
$secondaryCounts = isset($recordCounts['secondary']) ? $recordCounts['secondary'] : array();
$primaryStatuses = record_statuses('primary');
$headline = $primaryStatuses ? $primaryStatuses[0] : '';
$firstName = $customer['type'] === 'business' ? $customer['display_name'] : ($customer['first_name'] ? $customer['first_name'] : $customer['display_name']);
$cols = array_slice(record_fields('primary'), 0, 2);
$actionLabels = array(
    'login' => 'Signed in', 'logout' => 'Signed out', 'login_failed' => 'Failed sign-in attempt', 'view_invoice' => 'Viewed ' . vocab('invoice'),
    'pay_invoice' => 'Paid ' . vocab('invoice'), 'download_document' => 'Downloaded a document', 'upload_document' => 'Uploaded a document',
    'update_profile' => 'Updated profile', 'send_message' => 'Sent a message', 'change_password' => 'Changed password',
    'view_record' => 'Viewed ' . vocab('record'), 'register' => 'Created account', 'view_dashboard' => 'Opened overview',
    'search' => 'Searched the portal', 'print_invoice' => 'Printed ' . vocab('invoice'), 'update_payment_method' => 'Updated payment method',
);
?>
<div class="hero">
  <div>
    <h1>Welcome back, <?= e($firstName) ?></h1>
    <p><?= e(customer_ref($customer)) ?> &middot; <?= e(site('profile.portal.tagline')) ?></p>
  </div>
  <div class="actions">
    <a class="btn on-dark" href="/messages/compose"><?= icon('mail') ?> Message us</a>
    <?php if ((float)$balance['due'] > 0): ?>
      <a class="btn on-dark outline" href="/invoices?status=Open"><?= icon('card') ?> Pay <?= e(vocab('invoice')) ?></a>
    <?php else: ?>
      <a class="btn on-dark outline" href="/documents"><?= icon('upload') ?> Upload document</a>
    <?php endif; ?>
  </div>
</div>

<div class="grid cols-4">
  <div class="card stat">
    <div class="stat-icon"><?= icon('calendar', 20) ?></div>
    <div>
      <div class="stat-label"><?= e(vocab_uc('record', true)) ?></div>
      <div class="stat-value"><?= array_sum($primaryCounts) ?></div>
      <div class="stat-sub"><?= $headline !== '' ? (isset($primaryCounts[$headline]) ? $primaryCounts[$headline] : 0) . ' ' . e(strtolower($headline)) . ' &middot; ' : '' ?><a href="/records">View all</a></div>
    </div>
  </div>
  <?php if (has_secondary()): ?>
    <div class="card stat">
      <div class="stat-icon"><?= icon('layers', 20) ?></div>
      <div>
        <div class="stat-label"><?= e(vocab_uc('secondary_record', true)) ?></div>
        <div class="stat-value"><?= array_sum($secondaryCounts) ?></div>
        <div class="stat-sub"><a href="/records?kind=secondary">View all</a></div>
      </div>
    </div>
  <?php else: ?>
    <div class="card stat">
      <div class="stat-icon"><?= icon('folder', 20) ?></div>
      <div>
        <div class="stat-label">Documents</div>
        <div class="stat-value"><?= (int)$documentCount ?></div>
        <div class="stat-sub"><a href="/documents">Open library</a></div>
      </div>
    </div>
  <?php endif; ?>
  <div class="card stat">
    <div class="stat-icon accent"><?= icon('receipt', 20) ?></div>
    <div>
      <div class="stat-label">Balance due</div>
      <div class="stat-value"><?= e(money($balance['due'])) ?></div>
      <div class="stat-sub">
        <?php if ((int)$balance['n'] > 0): ?>
          <?= (int)$balance['n'] ?> open<?= (int)$balance['overdue'] > 0 ? ', ' . (int)$balance['overdue'] . ' overdue' : '' ?> &middot; <a href="/invoices">Review</a>
        <?php else: ?>
          You are all paid up
        <?php endif; ?>
      </div>
    </div>
  </div>
  <div class="card stat">
    <div class="stat-icon"><?= icon('mail', 20) ?></div>
    <div>
      <div class="stat-label">Unread messages</div>
      <div class="stat-value"><?= (int)$unread ?></div>
      <div class="stat-sub"><a href="/messages">Open inbox</a></div>
    </div>
  </div>
</div>

<div class="grid main-side">
  <div class="stack">
    <div class="card">
      <div class="card-head">
        <h2>Recent <?= e(vocab('record', true)) ?></h2>
        <a class="link" href="/records">View all</a>
      </div>
      <?php if ($recentRecords): ?>
        <div class="table-wrap">
          <table class="table">
            <thead><tr>
              <th>Reference</th>
              <?php foreach ($cols as $f): ?><th><?= e($f['label']) ?></th><?php endforeach; ?>
              <th>Status</th>
            </tr></thead>
            <tbody>
              <?php foreach ($recentRecords as $r): ?>
                <tr>
                  <td class="primary"><a href="/records/view?id=<?= (int)$r['id'] ?>"><?= e($r['ref']) ?></a></td>
                  <?php foreach ($cols as $f): ?><?= field_cell(isset($r['data'][$f['key']]) ? $r['data'][$f['key']] : '') ?><?php endforeach; ?>
                  <td><?= status_pill($r['status']) ?></td>
                </tr>
              <?php endforeach; ?>
            </tbody>
          </table>
        </div>
      <?php else: ?>
        <?= empty_state('calendar', 'No ' . vocab('record', true) . ' yet', 'When you have ' . vocab('record', true) . ' with us they will appear here.') ?>
      <?php endif; ?>
    </div>

    <div class="card">
      <div class="card-head">
        <h2><?= e(vocab_uc('invoice', true)) ?> to pay</h2>
        <a class="link" href="/invoices">All <?= e(vocab('invoice', true)) ?></a>
      </div>
      <?php if ($openInvoices): ?>
        <ul class="list">
          <?php foreach ($openInvoices as $inv): ?>
            <li>
              <span class="ico"><?= icon('receipt') ?></span>
              <span class="grow">
                <a class="title" href="/invoices/view?id=<?= (int)$inv['id'] ?>"><?= e($inv['invoice_no']) ?></a>
                <span class="meta">Due <?= e(fmt_date($inv['due'])) ?></span>
              </span>
              <?= status_pill($inv['status']) ?>
              <strong class="num"><?= e(money($inv['total'])) ?></strong>
              <a class="btn sm" href="/invoices/view?id=<?= (int)$inv['id'] ?>">Pay</a>
            </li>
          <?php endforeach; ?>
        </ul>
      <?php else: ?>
        <?= empty_state('check', 'Nothing to pay', 'You have no open ' . vocab('invoice', true) . ' right now.') ?>
      <?php endif; ?>
    </div>
  </div>

  <div class="stack">
    <div class="card">
      <div class="card-head"><h2>Messages</h2><a class="link" href="/messages">Inbox</a></div>
      <?php if ($recentMessages): ?>
        <ul class="list">
          <?php foreach ($recentMessages as $m): ?>
            <li>
              <span class="avatar soft"><?= e(initials($m['sender_name'])) ?></span>
              <span class="grow">
                <a class="title" href="/messages/thread?id=<?= (int)$m['thread_id'] ?>"><?= $m['subject'] ?></a>
                <span class="meta"><?= e($m['sender_name']) ?> &middot; <?= e(time_ago($m['created_at'])) ?></span>
              </span>
            </li>
          <?php endforeach; ?>
        </ul>
      <?php else: ?>
        <?= empty_state('mail', 'No messages', 'Questions? Send our team a secure message.', '<a class="btn sm" href="/messages/compose">New message</a>') ?>
      <?php endif; ?>
    </div>

    <div class="card">
      <div class="card-head"><h2>Documents</h2><a class="link" href="/documents">Library</a></div>
      <?php if ($recentDocuments): ?>
        <ul class="list">
          <?php foreach ($recentDocuments as $d): ?>
            <li>
              <span class="ico"><?= icon('file') ?></span>
              <span class="grow">
                <a class="title" href="/download.php?file=<?= e(urlencode($d['stored_name'])) ?>"><?= e($d['filename']) ?></a>
                <span class="meta"><?= e($d['doc_type']) ?> &middot; <?= e(fmt_date($d['uploaded_at'])) ?></span>
              </span>
            </li>
          <?php endforeach; ?>
        </ul>
      <?php else: ?>
        <?= empty_state('folder', 'No documents', 'Upload forms and supporting documents for our team.', '<a class="btn sm" href="/documents">Upload</a>') ?>
      <?php endif; ?>
    </div>

    <div class="card">
      <div class="card-head"><h2>Recent activity</h2></div>
      <?php if ($activity): ?>
        <ul class="list">
          <?php foreach ($activity as $a): ?>
            <li>
              <span class="ico"><?= icon('clock') ?></span>
              <span class="grow">
                <span class="title"><?= e(isset($actionLabels[$a['action']]) ? $actionLabels[$a['action']] : ucfirst(str_replace('_', ' ', $a['action']))) ?></span>
                <span class="meta"><?= e(time_ago($a['created_at'])) ?> &middot; <?= e($a['ip']) ?></span>
              </span>
            </li>
          <?php endforeach; ?>
        </ul>
      <?php else: ?>
        <div class="card-body muted">No recent activity.</div>
      <?php endif; ?>
    </div>
  </div>
</div>
