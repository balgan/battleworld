<div class="page-head">
  <div>
    <h1><?= e(vocab_uc('invoice', true)) ?></h1>
    <p>Review and pay your <?= e(vocab('invoice', true)) ?> online.</p>
  </div>
  <div class="actions">
    <a class="btn secondary" href="/billing/payment-method"><?= icon('card') ?> Payment method</a>
  </div>
</div>

<div class="grid cols-3">
  <div class="card stat">
    <div class="stat-icon accent"><?= icon('receipt', 20) ?></div>
    <div><div class="stat-label">Balance due</div><div class="stat-value"><?= e(money($summary['due'])) ?></div><div class="stat-sub">Open and overdue</div></div>
  </div>
  <div class="card stat">
    <div class="stat-icon"><?= icon('alert', 20) ?></div>
    <div><div class="stat-label">Overdue</div><div class="stat-value"><?= e(money($summary['overdue'])) ?></div><div class="stat-sub">Past the due date</div></div>
  </div>
  <div class="card stat">
    <div class="stat-icon"><?= icon('check', 20) ?></div>
    <div><div class="stat-label">Paid, last 12 months</div><div class="stat-value"><?= e(money($summary['paid_year'])) ?></div><div class="stat-sub">Thank you</div></div>
  </div>
</div>

<div class="card">
  <div class="filters">
    <div class="chips">
      <a class="chip<?= $status === '' ? ' active' : '' ?>" href="/invoices">All</a>
      <?php foreach (array('Open', 'Overdue', 'Paid') as $s): ?>
        <a class="chip<?= $status === $s ? ' active' : '' ?>" href="/invoices?status=<?= e($s) ?>"><?= e($s) ?></a>
      <?php endforeach; ?>
    </div>
  </div>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr>
          <th><?= sort_link(vocab_uc('invoice') . ' no.', 'invoice_no', $sort, $order) ?></th>
          <th><?= sort_link('Issued', 'issued', $sort, $order) ?></th>
          <th><?= sort_link('Due', 'due', $sort, $order) ?></th>
          <th><?= sort_link('Status', 'status', $sort, $order) ?></th>
          <th class="num"><?= sort_link('Amount', 'total', $sort, $order) ?></th>
          <th></th>
        </tr></thead>
        <tbody>
          <?php foreach ($rows as $r): $id = isset($r['id']) ? (int)$r['id'] : 0; $st = isset($r['status']) ? $r['status'] : ''; ?>
            <tr>
              <td class="primary"><a href="/invoices/view?id=<?= $id ?>"><?= e(isset($r['invoice_no']) ? $r['invoice_no'] : '') ?></a></td>
              <td class="nowrap"><?= e(fmt_date(isset($r['issued']) ? $r['issued'] : '')) ?></td>
              <td class="nowrap"><?= e(fmt_date(isset($r['due']) ? $r['due'] : '')) ?></td>
              <td><?= status_pill($st) ?></td>
              <td class="num"><strong><?= e(money(isset($r['total']) ? $r['total'] : 0)) ?></strong></td>
              <td class="num nowrap">
                <?php if ($st !== 'Paid'): ?><a class="btn sm" href="/invoices/view?id=<?= $id ?>">Pay now</a><?php endif; ?>
                <a class="btn ghost sm" href="/invoices/print?id=<?= $id ?>" target="_blank" rel="noopener" title="Printable copy"><?= icon('print', 16) ?></a>
              </td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('receipt', 'No ' . vocab('invoice', true) . ' to show', $status !== '' ? 'Nothing matches this filter.' : 'Your ' . vocab('invoice', true) . ' will appear here when they are issued.') ?>
  <?php endif; ?>
</div>
