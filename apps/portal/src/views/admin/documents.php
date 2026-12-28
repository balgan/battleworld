<div class="page-head">
  <div><h1>Document review</h1><p><?= number_format($pg['total']) ?> uploaded file<?= $pg['total'] === 1 ? '' : 's' ?> from <?= e(vocab('customer', true)) ?>.</p></div>
</div>

<div class="card">
  <form class="filters" method="get" action="/admin/documents">
    <select name="type">
      <option value="">All document types</option>
      <?php foreach ($types as $t): ?><option<?= $type === $t ? ' selected' : '' ?>><?= e($t) ?></option><?php endforeach; ?>
    </select>
    <button class="btn" type="submit">Filter</button>
  </form>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>File</th><th><?= e(vocab_uc('customer')) ?></th><th>Type</th><th>Size</th><th>Uploaded</th><th></th></tr></thead>
        <tbody>
          <?php foreach ($rows as $d): ?>
            <tr>
              <td class="primary"><a href="/download.php?file=<?= e(urlencode($d['stored_name'])) ?>&amp;inline=1" target="_blank" rel="noopener"><?= icon('file', 16) ?> <?= e($d['filename']) ?></a>
                <span class="sub mono">uploads/<?= e($d['stored_name']) ?></span></td>
              <td><a href="/admin/customers/view?id=<?= (int)$d['customer_id'] ?>"><?= e(strip_tags($d['display_name'])) ?></a><span class="sub mono"><?= e($d['customer_no']) ?></span></td>
              <td><?= e($d['doc_type']) ?></td>
              <td class="nowrap"><?= e(fmt_bytes($d['size_bytes'])) ?></td>
              <td class="nowrap"><?= e(fmt_date($d['uploaded_at'])) ?><span class="sub"><?= $d['uploader'] ? 'by ' . e($d['uploader']) : 'by staff' ?></span></td>
              <td class="num"><a class="btn ghost sm" href="/download.php?file=<?= e(urlencode($d['stored_name'])) ?>" title="Download"><?= icon('download', 16) ?></a></td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('folder', 'No documents', 'Uploaded files will be listed here for review.') ?>
  <?php endif; ?>
</div>
