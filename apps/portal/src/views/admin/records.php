<?php
$fields = array_slice(record_fields($kind), 0, 2);
$statuses = record_statuses($kind);
?>
<div class="page-head">
  <div>
    <h1><?= e(vocab_uc($entity, true)) ?></h1>
    <p><?= number_format($pg['total']) ?> <?= e(vocab($entity, $pg['total'] !== 1)) ?><?= $status !== '' ? ', status ' . e($status) : '' ?></p>
  </div>
</div>

<div class="card">
  <form class="filters" method="get" action="/admin/records">
    <?php if ($kind === 'secondary'): ?><input type="hidden" name="kind" value="secondary"><?php endif; ?>
    <div class="grow"><input type="search" name="q" value="<?= e($q) ?>" placeholder="Reference, <?= e(vocab('customer')) ?> name or keyword"></div>
    <select name="status">
      <option value="">Any status</option>
      <?php foreach ($statuses as $s): ?><option<?= $status === $s ? ' selected' : '' ?>><?= e($s) ?></option><?php endforeach; ?>
    </select>
    <button class="btn" type="submit">Filter</button>
  </form>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr>
          <th>Reference</th><th><?= e(vocab_uc('customer')) ?></th>
          <?php foreach ($fields as $f): ?><th><?= e($f['label']) ?></th><?php endforeach; ?>
          <th>Status</th><th>Change status</th>
        </tr></thead>
        <tbody>
          <?php foreach ($rows as $r): ?>
            <tr>
              <td class="primary nowrap"><a href="/records/view?id=<?= (int)$r['id'] ?>"><?= e($r['ref']) ?></a><span class="sub"><?= e(fmt_date($r['created_at'])) ?></span></td>
              <td><a href="/admin/customers/view?id=<?= (int)$r['customer_id'] ?>"><?= e(strip_tags($r['display_name'])) ?></a><span class="sub mono"><?= e($r['customer_no']) ?></span></td>
              <?php foreach ($fields as $f): ?><?= field_cell(isset($r['data'][$f['key']]) ? $r['data'][$f['key']] : '') ?><?php endforeach; ?>
              <td><?= status_pill($r['status']) ?></td>
              <td>
                <form class="inline-form" method="post" action="/admin/records/status">
                  <input type="hidden" name="id" value="<?= (int)$r['id'] ?>">
                  <select name="status" aria-label="New status">
                    <?php foreach ($statuses as $s): ?><option<?= $r['status'] === $s ? ' selected' : '' ?>><?= e($s) ?></option><?php endforeach; ?>
                  </select>
                  <button class="btn secondary sm" type="submit">Update</button>
                </form>
              </td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('calendar', 'Nothing matches', 'Adjust the filters to see more ' . vocab($entity, true) . '.') ?>
  <?php endif; ?>
</div>
