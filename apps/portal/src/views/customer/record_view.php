<?php
$fields = record_fields($kind);
$listUrl = $kind === 'secondary' ? '/records?kind=secondary' : '/records';
$known = array();
?>
<div class="crumbs"><a href="<?= e($listUrl) ?>"><?= e(vocab_uc($entity, true)) ?></a> <?= icon('chevron', 13) ?> <span><?= e($record['ref']) ?></span></div>
<div class="page-head">
  <div>
    <h1><?= e(vocab_uc($entity)) ?> <?= e($record['ref']) ?></h1>
    <p><?= status_pill($record['status']) ?> &nbsp; Added <?= e(fmt_date($record['created_at'])) ?></p>
  </div>
  <div class="actions">
    <a class="btn secondary" href="/messages/compose?subject=<?= e(urlencode('Question about ' . $record['ref'])) ?>"><?= icon('mail') ?> Ask a question</a>
    <a class="btn secondary" href="javascript:window.print()"><?= icon('print') ?> Print</a>
  </div>
</div>

<div class="grid main-side">
  <div class="card">
    <div class="card-head"><h2>Details</h2></div>
    <div class="card-body">
      <dl class="dl">
        <?php foreach ($fields as $f): $known[$f['key']] = true; ?>
          <div><dt><?= e($f['label']) ?></dt><dd><?= e(fmt_field(isset($record['data'][$f['key']]) ? $record['data'][$f['key']] : '')) ?></dd></div>
        <?php endforeach; ?>
        <?php foreach ($record['data'] as $key => $value): if (isset($known[$key])) { continue; } ?>
          <div><dt><?= e(ucfirst(str_replace('_', ' ', $key))) ?></dt><dd><?= e(fmt_field($value)) ?></dd></div>
        <?php endforeach; ?>
      </dl>
    </div>
  </div>
  <div class="card">
    <div class="card-head"><h2><?= e(vocab_uc('customer')) ?></h2></div>
    <div class="card-body">
      <?php if ($owner): ?>
        <dl class="dl one">
          <div><dt>Name</dt><dd><?= e($owner['display_name']) ?></dd></div>
          <div><dt><?= e(site('profile.portal.customer.id_label')) ?></dt><dd class="mono"><?= e($owner['customer_no']) ?></dd></div>
          <div><dt>Contact</dt><dd><?= e($owner['email']) ?><br><?= e($owner['phone']) ?></dd></div>
          <?php if ($owner['dob']): ?><div><dt>Date of birth</dt><dd><?= e(fmt_date($owner['dob'])) ?></dd></div><?php endif; ?>
        </dl>
      <?php endif; ?>
    </div>
  </div>
</div>
