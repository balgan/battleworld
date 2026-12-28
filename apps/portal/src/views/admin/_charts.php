<div class="grid cols-2">
  <div class="card">
    <div class="card-head"><h2>Billing, last 6 months</h2><span class="muted">Billed and collected by month</span></div>
    <div class="card-body"><?= $billing ?></div>
  </div>
  <div class="card">
    <div class="card-head"><h2>Portal sign-ins, last 14 days</h2><span class="muted">Daily count</span></div>
    <div class="card-body"><?= $signins ?></div>
  </div>
</div>
<div class="card" style="margin-top:20px">
  <div class="card-head"><h2><?= e(vocab_uc('record', true)) ?> by status</h2><a class="link" href="/admin/records">Manage</a></div>
  <div class="card-body"><?= $statuses ?></div>
</div>
