<?php
/** Invoice header, parties and line items; shared by the detail, print and staff views. */
$hq = site('company.hq', array());
?>
<div class="invoice-head">
  <div>
    <div style="display:flex;gap:12px;align-items:center;margin-bottom:14px">
      <?= logo_svg(40) ?>
      <div><strong style="font-family:var(--font-heading);font-size:18px"><?= e(site('company.legal_name', site('company.name'))) ?></strong>
        <div class="muted"><?= e(isset($hq['street']) ? $hq['street'] : '') ?>, <?= e(isset($hq['city']) ? $hq['city'] : '') ?>, <?= e(isset($hq['state']) ? $hq['state'] : '') ?> <?= e(isset($hq['zip']) ? $hq['zip'] : '') ?></div></div>
    </div>
    <div class="muted" style="text-transform:uppercase;letter-spacing:.05em;font-size:12px;font-weight:600">Billed to</div>
    <?php if ($owner): ?>
      <strong><?= e($owner['display_name']) ?></strong><br>
      <span class="muted"><?= e(customer_ref($owner)) ?></span><br>
      <?= e($owner['street']) ?><br><?= e($owner['city']) ?>, <?= e($owner['state']) ?> <?= e($owner['zip']) ?><br>
      <?= e($owner['email']) ?>
    <?php endif; ?>
  </div>
  <div style="text-align:right">
    <div class="muted" style="text-transform:uppercase;letter-spacing:.05em;font-size:12px;font-weight:600"><?= e(vocab_uc('invoice')) ?></div>
    <div class="mono" style="font-size:16px;font-weight:700"><?= e($invoice['invoice_no']) ?></div>
    <div class="amount"><?= e(money($invoice['total'])) ?></div>
    <div><?= status_pill($invoice['status']) ?></div>
    <div class="muted" style="margin-top:8px">Issued <?= e(fmt_date($invoice['issued'])) ?><br>Due <?= e(fmt_date($invoice['due'])) ?>
      <?php if ($invoice['paid_at']): ?><br>Paid <?= e(fmt_date($invoice['paid_at'])) ?><?php endif; ?></div>
  </div>
</div>
<div class="table-wrap">
  <table class="table">
    <thead><tr><th>Description</th><th class="num">Amount</th></tr></thead>
    <tbody>
      <?php foreach ($items as $item): ?>
        <tr><td><?= e($item['description']) ?></td><td class="num"><?= e(money($item['amount'])) ?></td></tr>
      <?php endforeach; ?>
      <?php if (!$items): ?><tr><td colspan="2" class="muted">No line items recorded.</td></tr><?php endif; ?>
    </tbody>
  </table>
</div>
<div class="totals" style="margin-top:14px">
  <div><span>Subtotal</span><span><?= e(money($invoice['total'])) ?></span></div>
  <div><span>Adjustments</span><span><?= e(money(0)) ?></span></div>
  <div class="grand"><span><?= $invoice['status'] === 'Paid' ? 'Total paid' : 'Amount due' ?></span><span><?= e(money($invoice['total'])) ?></span></div>
</div>
<?php if ($invoice['memo']): ?><p class="muted" style="margin-top:16px">Note: <?= e($invoice['memo']) ?></p><?php endif; ?>
