<div class="crumbs"><a href="/invoices"><?= e(vocab_uc('invoice', true)) ?></a> <?= icon('chevron', 13) ?> <span><?= e($invoice['invoice_no']) ?></span></div>
<div class="page-head">
  <div><h1><?= e(vocab_uc('invoice')) ?> <?= e($invoice['invoice_no']) ?></h1></div>
  <div class="actions">
    <a class="btn secondary" href="/invoices/print?id=<?= (int)$invoice['id'] ?>" target="_blank" rel="noopener"><?= icon('print') ?> Printable copy</a>
    <a class="btn secondary" href="/messages/compose?subject=<?= e(urlencode('Question about ' . $invoice['invoice_no'])) ?>"><?= icon('mail') ?> Billing question</a>
  </div>
</div>

<div class="grid main-side">
  <div class="card"><div class="card-body"><?php require __DIR__ . '/_invoice_body.php'; ?></div></div>

  <div class="card">
    <div class="card-head"><h2><?= $invoice['status'] === 'Paid' ? 'Payment' : 'Pay online' ?></h2></div>
    <div class="card-body">
      <?php if ($invoice['status'] === 'Paid'): ?>
        <div class="alert alert-success" style="margin:0"><?= icon('check') ?><div>Paid in full<?= $invoice['paid_at'] ? ' on ' . e(fmt_date($invoice['paid_at'])) : '' ?>. Thank you.</div></div>
      <?php elseif ($card): ?>
        <div class="paycard" style="margin-bottom:16px">
          <span class="chip-ico"><?= icon('card') ?></span>
          <div><strong><?= e($card['brand']) ?> ending <?= e($card['last4']) ?></strong><div class="muted">Expires <?= e($card['exp']) ?></div></div>
        </div>
        <form method="post" action="/invoices/pay">
          <input type="hidden" name="id" value="<?= (int)$invoice['id'] ?>">
          <button class="btn block" type="submit"><?= icon('lock') ?> Pay <?= e(money($invoice['total'])) ?></button>
        </form>
        <p class="muted" style="margin:12px 0 0">Your card is charged immediately. <a href="/billing/payment-method?return=<?= (int)$invoice['id'] ?>">Use a different card</a></p>
      <?php else: ?>
        <p class="muted">Add a card to pay this <?= e(vocab('invoice')) ?> online.</p>
        <a class="btn block" href="/billing/payment-method?return=<?= (int)$invoice['id'] ?>"><?= icon('card') ?> Add payment method</a>
      <?php endif; ?>
      <p class="muted" style="margin:16px 0 0">Prefer to pay by phone? Call <?= e(site('company.hq.phone', '')) ?> or email <a href="mailto:<?= e(site('company.emails.billing', site('company.emails.support'))) ?>"><?= e(site('company.emails.billing', site('company.emails.support'))) ?></a>.</p>
    </div>
  </div>
</div>
