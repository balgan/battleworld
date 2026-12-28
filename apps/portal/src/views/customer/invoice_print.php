<div class="sheet-actions">
  <a class="btn secondary" href="/invoices/view?id=<?= (int)$invoice['id'] ?>">Back</a>
  <button class="btn" type="button" onclick="window.print()"><?= icon('print') ?> Print</button>
</div>
<div class="sheet">
  <?php require __DIR__ . '/_invoice_body.php'; ?>
  <hr style="border:0;border-top:1px solid var(--line);margin:28px 0 14px">
  <p class="muted" style="margin:0">Please include <?= e($invoice['invoice_no']) ?> with your payment. Questions about this <?= e(vocab('invoice')) ?>?
    Contact <?= e(site('company.emails.billing', site('company.emails.support'))) ?> or <?= e(site('company.hq.phone', '')) ?>.</p>
</div>
