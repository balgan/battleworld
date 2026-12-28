<div class="page-head">
  <div>
    <h1><?= e(site('profile.portal.admin_title', 'Administration')) ?></h1>
    <p><?= e(date('l, F j')) ?> &middot; signed in as <?= e($user['full_name'] ? $user['full_name'] : $user['username']) ?></p>
  </div>
  <div class="actions">
    <a class="btn secondary" href="/admin/customers/export"><?= icon('download') ?> Export <?= e(vocab('customer', true)) ?></a>
    <a class="btn" href="/admin/messages?filter=unread"><?= icon('mail') ?> Unread messages</a>
  </div>
</div>

<div class="grid cols-4">
  <div class="card stat">
    <div class="stat-icon"><?= icon('users', 20) ?></div>
    <div><div class="stat-label"><?= e(vocab_uc('customer', true)) ?></div><div class="stat-value"><?= number_format($stats['customers']) ?></div>
      <div class="stat-sub"><?= number_format($stats['logins']) ?> with online access</div></div>
  </div>
  <div class="card stat">
    <div class="stat-icon"><?= icon('calendar', 20) ?></div>
    <div><div class="stat-label"><?= e(vocab_uc('record', true)) ?></div><div class="stat-value"><?= number_format($stats['records']) ?></div>
      <div class="stat-sub"><?= number_format($stats['records_recent']) ?> added in 30 days</div></div>
  </div>
  <div class="card stat">
    <div class="stat-icon accent"><?= icon('receipt', 20) ?></div>
    <div><div class="stat-label">Outstanding balance</div><div class="stat-value"><?= e('$' . number_format($stats['outstanding'])) ?></div>
      <div class="stat-sub"><a href="/admin/invoices?status=Overdue"><?= number_format($stats['overdue']) ?> overdue</a></div></div>
  </div>
  <div class="card stat">
    <div class="stat-icon"><?= icon('mail', 20) ?></div>
    <div><div class="stat-label">Unread messages</div><div class="stat-value"><?= number_format($stats['unread']) ?></div>
      <div class="stat-sub"><?= number_format($stats['documents']) ?> documents in 30 days</div></div>
  </div>
</div>

<div style="margin-top:20px"><?= $charts ?></div>

<div class="grid cols-2" style="margin-top:20px">
  <div class="card">
    <div class="card-head"><h2>Waiting for a reply</h2><a class="link" href="/admin/messages">Inbox</a></div>
    <?php if ($inbox): ?>
      <ul class="list">
        <?php foreach ($inbox as $t): ?>
          <li>
            <span class="dot"></span>
            <span class="grow">
              <a class="title" href="/admin/messages/thread?id=<?= (int)$t['thread_id'] ?>"><?= $t['subject'] ?></a>
              <span class="meta"><?= e(strip_tags($t['display_name'])) ?> &middot; <?= e(time_ago($t['last_at'])) ?></span>
            </span>
          </li>
        <?php endforeach; ?>
      </ul>
    <?php else: ?>
      <?= empty_state('check', 'Inbox zero', 'Every ' . vocab('customer') . ' message has been read.') ?>
    <?php endif; ?>
  </div>
  <div class="card">
    <div class="card-head"><h2>Oldest overdue <?= e(vocab('invoice', true)) ?></h2><a class="link" href="/admin/invoices?status=Overdue">All overdue</a></div>
    <?php if ($overdue): ?>
      <ul class="list">
        <?php foreach ($overdue as $inv): ?>
          <li>
            <span class="ico"><?= icon('receipt') ?></span>
            <span class="grow">
              <a class="title" href="/admin/invoices/view?id=<?= (int)$inv['id'] ?>"><?= e($inv['invoice_no']) ?></a>
              <span class="meta"><?= e(strip_tags($inv['display_name'])) ?> &middot; due <?= e(fmt_date($inv['due'])) ?></span>
            </span>
            <strong><?= e(money($inv['total'])) ?></strong>
          </li>
        <?php endforeach; ?>
      </ul>
    <?php else: ?>
      <?= empty_state('check', 'Nothing overdue', 'All ' . vocab('invoice', true) . ' are current.') ?>
    <?php endif; ?>
  </div>
</div>

<div class="card" style="margin-top:20px">
  <div class="card-head"><h2>Latest activity</h2><a class="link" href="/admin/audit">Audit log</a></div>
  <div class="table-wrap">
    <table class="table">
      <thead><tr><th>When</th><th>User</th><th>Action</th><th>Detail</th><th>IP address</th></tr></thead>
      <tbody>
        <?php foreach ($recentAudit as $a): ?>
          <tr>
            <td class="nowrap"><?= e(fmt_datetime($a['created_at'])) ?></td>
            <td><?= e($a['username'] !== null && $a['username'] !== '' ? $a['username'] : '(anonymous)') ?></td>
            <td><span class="pill pill-<?= strpos($a['action'], 'fail') !== false || strpos($a['action'], 'denied') !== false ? 'bad' : 'neutral' ?>"><?= e($a['action']) ?></span></td>
            <td><div class="truncate"><?= e($a['detail']) ?></div></td>
            <td class="mono"><?= e($a['ip']) ?></td>
          </tr>
        <?php endforeach; ?>
      </tbody>
    </table>
  </div>
</div>
