<?php
$fields = customer_fields();
$isBusiness = $customer['type'] === 'business';
$balance = 0;
foreach ($invoices as $inv) {
    if ($inv['status'] !== 'Paid') {
        $balance += (float)$inv['total'];
    }
}
?>
<div class="crumbs"><a href="/admin/customers"><?= e(vocab_uc('customer', true)) ?></a> <?= icon('chevron', 13) ?> <span><?= e($customer['customer_no']) ?></span></div>
<div class="page-head">
  <div style="display:flex;gap:16px;align-items:center">
    <span class="avatar lg"><?= e(initials($customer['display_name'])) ?></span>
    <div>
      <h1><?= e(strip_tags($customer['display_name'])) ?></h1>
      <p><span class="mono"><?= e(customer_ref($customer)) ?></span> &middot; <?= e(ucfirst($customer['type'])) ?> &middot; <?= e(vocab('customer')) ?> since <?= e(fmt_date($customer['created_at'])) ?></p>
    </div>
  </div>
  <div class="actions">
    <a class="btn secondary" href="mailto:<?= e($customer['email']) ?>"><?= icon('mail') ?> Email</a>
    <a class="btn secondary" href="/profile?customer_id=<?= (int)$customer['id'] ?>"><?= icon('eye') ?> View as <?= e(vocab('customer')) ?></a>
  </div>
</div>

<div class="grid main-side">
  <div class="stack">
    <div class="card">
      <div class="card-head"><h2>Record</h2></div>
      <div class="card-body">
        <dl class="dl auto">
          <?php if ($isBusiness): ?><div><dt>Company</dt><dd><?= e($customer['company_name']) ?></dd></div><?php endif; ?>
          <div><dt><?= $isBusiness ? 'Contact' : 'Name' ?></dt><dd><?= e(trim($customer['first_name'] . ' ' . $customer['last_name'])) ?></dd></div>
          <div><dt>Email</dt><dd><?= e($customer['email']) ?></dd></div>
          <div><dt>Phone</dt><dd><?= e($customer['phone']) ?></dd></div>
          <div><dt>Address</dt><dd><?= e($customer['street']) ?><br><?= e($customer['city']) ?>, <?= e($customer['state']) ?> <?= e($customer['zip']) ?></dd></div>
          <?php if (!$isBusiness): ?><div><dt>Date of birth</dt><dd><?= e(fmt_date($customer['dob'])) ?></dd></div><?php endif; ?>
          <div><dt><?= e(tax_id_label($customer['type'])) ?></dt><dd class="mono"><?= e($customer['tax_id'] ? $customer['tax_id'] : '-') ?></dd></div>
          <?php foreach ($fields as $f): ?>
            <div><dt><?= e($f['label']) ?><?= !empty($f['sensitive']) ? ' ' . icon('lock', 12) : '' ?></dt>
              <dd<?= !empty($f['sensitive']) ? ' class="mono"' : '' ?>><?= e(fmt_field(isset($customer['extra'][$f['key']]) ? $customer['extra'][$f['key']] : '')) ?></dd></div>
          <?php endforeach; ?>
        </dl>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2><?= e(vocab_uc('record', true)) ?><?= has_secondary() ? ' and ' . e(vocab('secondary_record', true)) : '' ?></h2><span class="muted"><?= count($records) ?></span></div>
      <?php if ($records): ?>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Reference</th><th>Type</th><th>Summary</th><th>Status</th><th>Added</th></tr></thead>
            <tbody>
              <?php foreach ($records as $r): $summary = array(); foreach (array_slice($r['data'], 0, 3) as $v) { $summary[] = fmt_field($v); } ?>
                <tr>
                  <td class="primary"><a href="/records/view?id=<?= (int)$r['id'] ?>"><?= e($r['ref']) ?></a></td>
                  <td><?= e(vocab_uc(kind_entity($r['kind']))) ?></td>
                  <td><div class="truncate"><?= e(implode(' · ', $summary)) ?></div></td>
                  <td><?= status_pill($r['status']) ?></td>
                  <td class="nowrap"><?= e(fmt_date($r['created_at'])) ?></td>
                </tr>
              <?php endforeach; ?>
            </tbody>
          </table>
        </div>
      <?php else: ?>
        <div class="card-body muted">Nothing on file.</div>
      <?php endif; ?>
    </div>

    <div class="card">
      <div class="card-head"><h2><?= e(vocab_uc('invoice', true)) ?></h2><span class="muted">Balance <?= e(money($balance)) ?></span></div>
      <?php if ($invoices): ?>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Number</th><th>Issued</th><th>Due</th><th>Status</th><th class="num">Amount</th></tr></thead>
            <tbody>
              <?php foreach ($invoices as $inv): ?>
                <tr>
                  <td class="primary"><a href="/admin/invoices/view?id=<?= (int)$inv['id'] ?>"><?= e($inv['invoice_no']) ?></a></td>
                  <td class="nowrap"><?= e(fmt_date($inv['issued'])) ?></td>
                  <td class="nowrap"><?= e(fmt_date($inv['due'])) ?></td>
                  <td><?= status_pill($inv['status']) ?></td>
                  <td class="num"><?= e(money($inv['total'])) ?></td>
                </tr>
              <?php endforeach; ?>
            </tbody>
          </table>
        </div>
      <?php else: ?>
        <div class="card-body muted">No <?= e(vocab('invoice', true)) ?>.</div>
      <?php endif; ?>
    </div>
  </div>

  <div class="stack">
    <div class="card">
      <div class="card-head"><h2>Portal access</h2></div>
      <div class="card-body">
        <?php if ($login): ?>
          <dl class="dl one">
            <div><dt>Username</dt><dd class="mono"><?= e($login['username']) ?></dd></div>
            <div><dt>Role</dt><dd><?= e(ucfirst($login['role'])) ?> &middot; <?= pg_bool($login['is_active']) ? 'Active' : 'Deactivated' ?></dd></div>
            <div><dt>Last sign-in</dt><dd><?= e(fmt_datetime($login['last_login'], 'Never')) ?></dd></div>
            <div><dt>Failed attempts</dt><dd><?= (int)$login['failed_logins'] ?></dd></div>
          </dl>
        <?php else: ?>
          <p class="muted" style="margin:0">This <?= e(vocab('customer')) ?> has not registered for online access.</p>
        <?php endif; ?>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2>Cards on file</h2></div>
      <div class="card-body">
        <?php if ($cards): foreach ($cards as $card): ?>
          <div class="paycard" style="margin-bottom:10px">
            <span class="chip-ico"><?= icon('card') ?></span>
            <div>
              <strong><?= e($card['brand']) ?></strong>
              <div><span class="secret" data-secret="<?= e($card['card_number']) ?>"><span class="mono"><?= e(mask_tail($card['card_number'])) ?></span><button type="button">Show</button></span></div>
              <div class="muted">Expires <?= e($card['exp']) ?> &middot; ZIP <?= e($card['billing_zip']) ?></div>
            </div>
          </div>
        <?php endforeach; else: ?>
          <p class="muted" style="margin:0">No payment method stored.</p>
        <?php endif; ?>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2>Documents</h2><span class="muted"><?= count($documents) ?></span></div>
      <?php if ($documents): ?>
        <ul class="list">
          <?php foreach ($documents as $d): ?>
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
        <div class="card-body muted">No documents.</div>
      <?php endif; ?>
    </div>

    <div class="card">
      <div class="card-head"><h2>Conversations</h2><span class="muted"><?= count($threads) ?></span></div>
      <?php if ($threads): ?>
        <ul class="list">
          <?php foreach ($threads as $t): ?>
            <li>
              <span class="dot<?= (int)$t['unread_staff'] > 0 ? '' : ' off' ?>"></span>
              <span class="grow">
                <a class="title" href="/admin/messages/thread?id=<?= (int)$t['thread_id'] ?>"><?= $t['subject'] ?></a>
                <span class="meta"><?= (int)$t['cnt'] ?> messages &middot; <?= e(time_ago($t['last_at'])) ?></span>
              </span>
            </li>
          <?php endforeach; ?>
        </ul>
      <?php else: ?>
        <div class="card-body muted">No conversations.</div>
      <?php endif; ?>
    </div>

    <div class="card">
      <div class="card-head"><h2>Internal notes</h2></div>
      <div class="card-body">
        <form method="post" action="/admin/customers/notes">
          <input type="hidden" name="id" value="<?= (int)$customer['id'] ?>">
          <div class="field"><textarea name="notes" rows="4" placeholder="Visible to staff only"><?= e($customer['notes']) ?></textarea></div>
          <button class="btn secondary sm" type="submit">Save notes</button>
        </form>
      </div>
    </div>
  </div>
</div>
