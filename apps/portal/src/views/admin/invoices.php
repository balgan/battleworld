<div class="page-head">
  <div><h1><?= e(vocab_uc('invoice', true)) ?></h1><p><?= number_format($pg['total']) ?> <?= e(vocab('invoice', $pg['total'] !== 1)) ?></p></div>
</div>

<div class="grid cols-3">
  <div class="card stat"><div class="stat-icon accent"><?= icon('receipt', 20) ?></div>
    <div><div class="stat-label">Open</div><div class="stat-value"><?= e(money($totals['open'])) ?></div><div class="stat-sub">Not yet due</div></div></div>
  <div class="card stat"><div class="stat-icon"><?= icon('alert', 20) ?></div>
    <div><div class="stat-label">Overdue</div><div class="stat-value"><?= e(money($totals['overdue'])) ?></div><div class="stat-sub">Past due date</div></div></div>
  <div class="card stat"><div class="stat-icon"><?= icon('check', 20) ?></div>
    <div><div class="stat-label">Collected, 30 days</div><div class="stat-value"><?= e(money($totals['paid_30'])) ?></div><div class="stat-sub">Payments received</div></div></div>
</div>

<div class="card">
  <form class="filters" method="get" action="/admin/invoices">
    <div class="grow"><input type="search" name="q" value="<?= e($q) ?>" placeholder="Number or <?= e(vocab('customer')) ?> name"></div>
    <select name="status">
      <option value="">Any status</option>
      <?php foreach (array('Open', 'Overdue', 'Paid') as $s): ?><option<?= $status === $s ? ' selected' : '' ?>><?= e($s) ?></option><?php endforeach; ?>
    </select>
    <button class="btn" type="submit">Filter</button>
  </form>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>Number</th><th><?= e(vocab_uc('customer')) ?></th><th>Issued</th><th>Due</th><th>Status</th><th class="num">Amount</th></tr></thead>
        <tbody>
          <?php foreach ($rows as $r): ?>
            <tr>
              <td class="primary"><a href="/admin/invoices/view?id=<?= (int)$r['id'] ?>"><?= e($r['invoice_no']) ?></a></td>
              <td><a href="/admin/customers/view?id=<?= (int)$r['customer_id'] ?>"><?= e(strip_tags($r['display_name'])) ?></a><span class="sub mono"><?= e($r['customer_no']) ?></span></td>
              <td class="nowrap"><?= e(fmt_date($r['issued'])) ?></td>
              <td class="nowrap"><?= e(fmt_date($r['due'])) ?></td>
              <td><?= status_pill($r['status']) ?></td>
              <td class="num"><strong><?= e(money($r['total'])) ?></strong></td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('receipt', 'Nothing matches', 'Adjust the filters to see more ' . vocab('invoice', true) . '.') ?>
  <?php endif; ?>
</div>
