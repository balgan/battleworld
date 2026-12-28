<?php
$fields = record_fields($kind);
$listFields = array_slice($fields, 0, 3);
$statuses = record_statuses($kind);
$base = $kind === 'secondary' ? array('kind' => 'secondary') : array();
?>
<div class="page-head">
  <div>
    <h1><?= e(vocab_uc($entity, true)) ?></h1>
    <p>Your <?= e(vocab($entity, true)) ?> with <?= e(site('company.name')) ?>.</p>
  </div>
  <div class="actions">
    <a class="btn secondary" href="/messages/compose"><?= icon('mail') ?> Ask about <?= e(a_or_an(vocab($entity))) ?> <?= e(vocab($entity)) ?></a>
  </div>
</div>

<div class="card">
  <div class="filters">
    <div class="chips">
      <a class="chip<?= $status === '' ? ' active' : '' ?>" href="<?= e(url('/records', $base)) ?>">All</a>
      <?php foreach ($statuses as $s): ?>
        <a class="chip<?= $status === $s ? ' active' : '' ?>" href="<?= e(url('/records', $base + array('status' => $s))) ?>"><?= e($s) ?></a>
      <?php endforeach; ?>
    </div>
  </div>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr>
          <th><?= sort_link('Reference', 'ref', $sort, $order) ?></th>
          <?php foreach ($listFields as $f): ?>
            <th><?= sort_link($f['label'], "data->>'" . $f['key'] . "'", $sort, $order) ?></th>
          <?php endforeach; ?>
          <th><?= sort_link('Status', 'status', $sort, $order) ?></th>
          <th><?= sort_link('Added', 'created_at', $sort, $order) ?></th>
          <th></th>
        </tr></thead>
        <tbody>
          <?php foreach ($rows as $r): ?>
            <tr>
              <td class="primary"><a href="/records/view?id=<?= isset($r['id']) ? (int)$r['id'] : 0 ?>"><?= e(isset($r['ref']) ? $r['ref'] : '') ?></a></td>
              <?php foreach ($listFields as $f): ?>
                <?= field_cell(isset($r['data'][$f['key']]) ? $r['data'][$f['key']] : '') ?>
              <?php endforeach; ?>
              <td><?= status_pill(isset($r['status']) ? $r['status'] : '') ?></td>
              <td class="nowrap"><?= e(fmt_date(isset($r['created_at']) ? $r['created_at'] : '')) ?></td>
              <td class="num"><a class="btn ghost sm" href="/records/view?id=<?= isset($r['id']) ? (int)$r['id'] : 0 ?>">Details <?= icon('chevron', 14) ?></a></td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state($kind === 'secondary' ? 'layers' : 'calendar', 'No ' . vocab($entity, true) . ' to show',
        $status !== '' ? 'Nothing matches this filter. Try another status.' : 'When you have ' . vocab($entity, true) . ' with us they will appear here.') ?>
  <?php endif; ?>
</div>
