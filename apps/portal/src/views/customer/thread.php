<div class="crumbs"><a href="/messages">Messages</a> <?= icon('chevron', 13) ?> <span>Conversation</span></div>
<div class="page-head">
  <div><h1><?= $messages[0]['subject'] ?></h1><p><?= count($messages) ?> message<?= count($messages) === 1 ? '' : 's' ?> &middot; started <?= e(fmt_date($messages[0]['created_at'])) ?></p></div>
</div>

<div class="card">
  <div class="card-body">
    <div class="thread">
      <?php foreach ($messages as $m): $staff = pg_bool($m['from_staff']); ?>
        <div class="msg<?= $staff ? '' : ' mine' ?>">
          <div class="by">
            <?php if ($staff): ?><span class="tag"><?= e(site('company.short_name', 'Staff')) ?></span><?php endif; ?>
            <strong><?= e($m['sender_name']) ?></strong> <span><?= e(fmt_datetime($m['created_at'])) ?></span>
          </div>
          <div class="bubble">
            <div class="subject"><?= $m['subject'] ?></div>
            <div><?= nl2br($m['body']) ?></div>
          </div>
        </div>
      <?php endforeach; ?>
    </div>
  </div>
  <div class="card-foot">
    <form method="post" action="/messages/reply">
      <input type="hidden" name="thread_id" value="<?= (int)$threadId ?>">
      <div class="field"><label for="body">Reply</label><textarea id="body" name="body" placeholder="Write your reply" required></textarea></div>
      <button class="btn" type="submit"><?= icon('mail') ?> Send reply</button>
    </form>
  </div>
</div>
