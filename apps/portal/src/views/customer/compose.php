<div class="crumbs"><a href="/messages">Messages</a> <?= icon('chevron', 13) ?> <span>New message</span></div>
<div class="page-head">
  <div><h1>New message</h1><p>Messages are private and go straight to our team. Please do not use this for emergencies.</p></div>
</div>

<?php if ($error !== ''): ?>
  <div class="alert alert-error"><?= icon('alert') ?><div><?= e($error) ?></div></div>
<?php endif; ?>

<div class="card" style="max-width:760px">
  <div class="card-body">
    <form method="post" action="/messages/compose">
      <div class="field">
        <label for="subject">Subject</label>
        <input type="text" id="subject" name="subject" list="subjects" value="<?= e($subject) ?>" placeholder="Choose a topic or type your own" required>
        <datalist id="subjects">
          <?php foreach ($subjects as $s): ?><option value="<?= e($s) ?>"></option><?php endforeach; ?>
        </datalist>
      </div>
      <div class="field">
        <label for="body">Message</label>
        <textarea id="body" name="body" rows="8" required><?= e($body) ?></textarea>
      </div>
      <div class="form-actions">
        <button class="btn" type="submit"><?= icon('mail') ?> Send message</button>
        <a class="btn secondary" href="/messages">Cancel</a>
      </div>
    </form>
  </div>
</div>
