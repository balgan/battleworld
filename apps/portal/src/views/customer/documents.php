<div class="page-head">
  <div>
    <h1>Documents</h1>
    <p>Files you have shared with <?= e(site('company.name')) ?> and documents we have sent you.</p>
  </div>
</div>

<div class="grid main-side">
  <div class="card">
    <div class="card-head"><h2>Your library</h2><span class="muted"><?= (int)$pg['total'] ?> file<?= $pg['total'] === 1 ? '' : 's' ?></span></div>
    <?php if ($rows): ?>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>File</th><th>Type</th><th>Size</th><th>Uploaded</th><th></th></tr></thead>
          <tbody>
            <?php foreach ($rows as $d): ?>
              <tr>
                <td class="primary">
                  <a href="/documents/download?id=<?= (int)$d['id'] ?>"><?= icon('file', 16) ?> <?= e($d['filename']) ?></a>
                  <?php if ($d['uploader']): ?><span class="sub">by <?= e($d['uploader']) ?></span><?php endif; ?>
                </td>
                <td><?= e($d['doc_type']) ?></td>
                <td class="nowrap"><?= e(fmt_bytes($d['size_bytes'])) ?></td>
                <td class="nowrap"><?= e(fmt_date($d['uploaded_at'])) ?></td>
                <td class="num nowrap">
                  <a class="btn ghost sm" href="/uploads/<?= e(implode('/', array_map('rawurlencode', explode('/', $d['stored_name'])))) ?>" target="_blank" rel="noopener" title="Open in a new tab"><?= icon('external', 16) ?></a>
                  <a class="btn ghost sm" href="/documents/download?id=<?= (int)$d['id'] ?>" title="Download"><?= icon('download', 16) ?></a>
                </td>
              </tr>
            <?php endforeach; ?>
          </tbody>
        </table>
      </div>
      <?= pager_html($pg) ?>
    <?php else: ?>
      <?= empty_state('folder', 'No documents yet', 'Upload forms, identification or supporting paperwork and our team will be notified.') ?>
    <?php endif; ?>
  </div>

  <div class="card">
    <div class="card-head"><h2>Upload a document</h2></div>
    <div class="card-body">
      <form method="post" action="/documents/upload" enctype="multipart/form-data">
        <div class="field">
          <label for="doc_type">Document type</label>
          <select id="doc_type" name="doc_type">
            <?php foreach ($types as $t): ?><option><?= e($t) ?></option><?php endforeach; ?>
            <option>Other</option>
          </select>
        </div>
        <div class="field">
          <label for="document">File</label>
          <input type="file" id="document" name="document" accept=".pdf,.jpg,.jpeg,.png,.gif,.tif,.tiff,.doc,.docx,.txt" required>
          <div class="hint">PDF, image or Word document, up to <?= (int)$maxMb ?> MB.</div>
        </div>
        <button class="btn block" type="submit"><?= icon('upload') ?> Upload</button>
      </form>
    </div>
  </div>
</div>
