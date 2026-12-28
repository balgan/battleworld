<div class="crumbs"><a href="/admin/invoices"><?= e(vocab_uc('invoice', true)) ?></a> <?= icon('chevron', 13) ?> <span><?= e($invoice['invoice_no']) ?></span></div>
<div class="page-head">
  <div><h1><?= e(vocab_uc('invoice')) ?> <?= e($invoice['invoice_no']) ?></h1></div>
  <div class="actions">
    <a class="btn secondary" href="/invoices/print?id=<?= (int)$invoice['id'] ?>" target="_blank" rel="noopener"><?= icon('print') ?> Printable copy</a>
    <?php if ($owner): ?><a class="btn secondary" href="/admin/customers/view?id=<?= (int)$owner['id'] ?>"><?= icon('user') ?> <?= e(vocab_uc('customer')) ?> record</a><?php endif; ?>
    <?php if ($invoice['status'] !== 'Paid'): ?>
      <form method="post" action="/admin/invoices/view?id=<?= (int)$invoice['id'] ?>" style="display:inline">
        <input type="hidden" name="action" value="mark_paid">
        <button class="btn" type="submit"><?= icon('check') ?> Mark as paid</button>
      </form>
    <?php endif; ?>
  </div>
</div>
<div class="card" style="max-width:860px"><div class="card-body"><?php require dirname(__DIR__) . '/customer/_invoice_body.php'; ?></div></div>
