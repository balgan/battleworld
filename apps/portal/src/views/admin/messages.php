<div class="page-head">
  <div><h1>Message inbox</h1><p>Secure messages from <?= e(vocab('customer', true)) ?>.</p></div>
  <div class="actions chips">
    <a class="chip<?= $onlyUnread ? '' : ' active' ?>" href="/admin/messages">All conversations</a>
    <a class="chip<?= $onlyUnread ? ' active' : '' ?>" href="/admin/messages?filter=unread">Unread</a>
  </div>
</div>

<div class="card">
  <?php if ($threads): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th></th><th><?= e(vocab_uc('customer')) ?></th><th>Subject</th><th>Latest message</th><th class="num">Messages</th><th>Updated</th></tr></thead>
        <tbody>
          <?php foreach ($threads as $t): $unread = (int)$t['unread_staff'] > 0; ?>
            <tr>
              <td><span class="dot<?= $unread ? '' : ' off' ?>" title="<?= $unread ? 'Unread' : '' ?>"></span></td>
              <td class="nowrap"><a href="/admin/customers/view?id=<?= (int)$t['customer_id'] ?>"><?= e(strip_tags($t['display_name'])) ?></a><span class="sub mono"><?= e($t['customer_no']) ?></span></td>
              <td class="primary"><a href="/admin/messages/thread?id=<?= (int)$t['thread_id'] ?>"<?= $unread ? ' style="font-weight:700"' : '' ?>><?= $t['subject'] ?></a></td>
              <td><div class="truncate"><?= $t['last_body'] ?></div></td>
              <td class="num"><?= (int)$t['cnt'] ?></td>
              <td class="nowrap"><?= e(time_ago($t['last_at'])) ?></td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('mail', 'No conversations', $onlyUnread ? 'Every message has been read.' : 'Messages from ' . vocab('customer', true) . ' will appear here.') ?>
  <?php endif; ?>
</div>
