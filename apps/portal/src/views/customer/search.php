<?php
$labels = array(
    'records' => vocab_uc('record', true) . (has_secondary() ? ' and ' . vocab('secondary_record', true) : ''),
    'invoices' => vocab_uc('invoice', true),
    'documents' => 'Documents',
    'messages' => 'Messages',
);
$links = array(
    'records' => '/records/view?id=',
    'invoices' => '/invoices/view?id=',
    'documents' => '/documents/download?id=',
    'messages' => '/messages/thread?id=',
);
$summarise = function ($detail) {
    $decoded = json_decode((string)$detail, true);
    if (is_array($decoded)) {
        $parts = array();
        foreach (array_slice($decoded, 0, 3) as $value) {
            $parts[] = fmt_field($value);
        }
        return implode(' · ', $parts);
    }
    return (string)$detail;
};
$shortDate = function ($value) {
    $value = (string)$value;
    return preg_match('/^\d{4}-\d{2}-\d{2}/', $value) ? fmt_date(substr($value, 0, 10)) : $value;
};
?>
<div class="page-head">
  <div>
    <h1>Search</h1>
    <p><?php if (trim($q) !== ''): ?><?= (int)$total ?> result<?= $total === 1 ? '' : 's' ?> for &ldquo;<?= e($q) ?>&rdquo;<?php else: ?>Find anything in your account.<?php endif; ?></p>
  </div>
</div>

<div class="card">
  <div class="card-body">
    <form method="get" action="/search" class="form-actions" style="margin:0">
      <div style="flex:1;min-width:220px"><input type="search" name="q" value="<?= e($q) ?>" placeholder="Reference number, status, file name or keyword" autofocus></div>
      <button class="btn" type="submit"><?= icon('search') ?> Search</button>
    </form>
  </div>
</div>

<?php if (trim($q) === ''): ?>
  <div class="card"><?= empty_state('search', 'Search your account', 'Look up ' . vocab('record', true) . ', ' . vocab('invoice', true) . ', documents and messages by reference or keyword.') ?></div>
<?php else: ?>
  <?php foreach ($sections as $name => $section): ?>
    <div class="card">
      <div class="card-head"><h2><?= e($labels[$name]) ?></h2><span class="muted"><?= count($section['rows']) ?> found</span></div>
      <?php if ($section['error'] !== ''): ?>
        <div class="card-body"><div class="alert alert-error" style="margin:0"><?= icon('alert') ?><div><?= e($section['error']) ?></div></div></div>
      <?php elseif (!$section['rows']): ?>
        <div class="card-body muted">No matches in <?= e(strtolower($labels[$name])) ?>.</div>
      <?php else: ?>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Reference</th><th>Details</th><th>Status</th><th>Date</th></tr></thead>
            <tbody>
              <?php foreach ($section['rows'] as $row): ?>
                <tr>
                  <td class="primary"><a href="<?= e($links[$name] . (isset($row['id']) ? $row['id'] : '')) ?>"><?= e(isset($row['title']) ? $row['title'] : '') ?></a></td>
                  <td><div class="truncate"><?= e($summarise(isset($row['detail']) ? $row['detail'] : '')) ?></div></td>
                  <td><?= isset($row['status']) && $row['status'] !== '' ? ($name === 'messages' ? e($row['status']) : status_pill($row['status'])) : '' ?></td>
                  <td class="nowrap"><?= e($shortDate(isset($row['dated']) ? $row['dated'] : '')) ?></td>
                </tr>
              <?php endforeach; ?>
            </tbody>
          </table>
        </div>
      <?php endif; ?>
    </div>
  <?php endforeach; ?>
<?php endif; ?>
