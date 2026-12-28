<div class="crumbs"><a href="/admin/messages">Message inbox</a> <?= icon('chevron', 13) ?> <span>Conversation #<?= (int)$threadId ?></span></div>
<div class="page-head">
  <div>
    <h1><?= $messages[0]['subject'] ?></h1>
    <p><?php if ($customer): ?><a href="/admin/customers/view?id=<?= (int)$customer['id'] ?>"><?= e(strip_tags($customer['display_name'])) ?></a> &middot; <span class="mono"><?= e($customer['customer_no']) ?></span> &middot; <?= e($customer['email']) ?><?php endif; ?></p>
  </div>
</div>

<div class="card">
  <div class="card-body">
    <div class="thread">
      <?php foreach ($messages as $m): $staff = pg_bool($m['from_staff']); ?>
        <div class="msg<?= $staff ? ' mine' : '' ?>">
          <div class="by">
            <?php if ($staff): ?><span class="tag">Staff</span><?php endif; ?>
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
    <form method="post" action="/admin/messages/reply">
      <input type="hidden" name="thread_id" value="<?= (int)$threadId ?>">
      <div class="field"><label for="body">Reply as <?= e($user['full_name'] ? $user['full_name'] : $user['username']) ?></label>
        <textarea id="body" name="body" placeholder="Write a reply to the <?= e(vocab('customer')) ?>" required></textarea></div>
      <button class="btn" type="submit"><?= icon('mail') ?> Send reply</button>
    </form>
  </div>
</div>
