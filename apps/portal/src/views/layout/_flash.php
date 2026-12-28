<?php foreach (take_flashes() as $f): ?>
  <div class="alert alert-<?= e($f['type']) ?>">
    <?= icon($f['type'] === 'success' ? 'check' : ($f['type'] === 'error' ? 'alert' : 'activity')) ?>
    <div><?= e($f['message']) ?></div>
  </div>
<?php endforeach; ?>
