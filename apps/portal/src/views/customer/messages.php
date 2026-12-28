<div class="page-head">
  <div><h1>Messages</h1><p>Secure conversations with the <?= e(site('company.name')) ?> team.</p></div>
  <div class="actions"><a class="btn" href="/messages/compose"><?= icon('plus') ?> New message</a></div>
</div>

<div class="card">
  <?php if ($threads): ?>
    <ul class="list">
      <?php foreach ($threads as $t): $unread = (int)$t['unread_customer'] > 0; ?>
        <li>
          <span class="dot<?= $unread ? '' : ' off' ?>" title="<?= $unread ? 'Unread reply' : '' ?>"></span>
          <span class="avatar soft"><?= e(initials($t['last_sender'])) ?></span>
          <span class="grow">
            <a class="title" href="/messages/thread?id=<?= (int)$t['thread_id'] ?>"<?= $unread ? ' style="font-weight:700"' : '' ?>><?= $t['subject'] ?></a>
            <span class="meta"><?= pg_bool($t['last_from_staff']) ? e($t['last_sender']) : 'You' ?>: <?= e(mb_substr(strip_tags($t['last_body']), 0, 110)) ?></span>
          </span>
          <span class="muted nowrap"><?= (int)$t['cnt'] ?> message<?= (int)$t['cnt'] === 1 ? '' : 's' ?></span>
          <span class="muted nowrap"><?= e(time_ago($t['last_at'])) ?></span>
        </li>
      <?php endforeach; ?>
    </ul>
  <?php else: ?>
    <?= empty_state('mail', 'No conversations yet', 'Send us a secure message and we will reply here, usually within one business day.', '<a class="btn" href="/messages/compose">New message</a>') ?>
  <?php endif; ?>
</div>
