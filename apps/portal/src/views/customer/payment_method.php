<div class="crumbs"><a href="/invoices"><?= e(vocab_uc('invoice', true)) ?></a> <?= icon('chevron', 13) ?> <span>Payment method</span></div>
<div class="page-head">
  <div><h1>Payment method</h1><p>The card we use when you pay <?= e(vocab('invoice', true)) ?> online.</p></div>
</div>

<?php if ($errors): ?>
  <div class="alert alert-error"><?= icon('alert') ?><div><ul><?php foreach ($errors as $err): ?><li><?= e($err) ?></li><?php endforeach; ?></ul></div></div>
<?php endif; ?>

<div class="grid cols-2">
  <div class="card">
    <div class="card-head"><h2>Card on file</h2></div>
    <div class="card-body">
      <?php if ($card): ?>
        <div class="paycard">
          <span class="chip-ico"><?= icon('card') ?></span>
          <div style="flex:1">
            <strong><?= e($card['brand']) ?></strong>
            <div class="mono">&bull;&bull;&bull;&bull; &bull;&bull;&bull;&bull; &bull;&bull;&bull;&bull; <?= e($card['last4']) ?></div>
            <div class="muted">Expires <?= e($card['exp']) ?> &middot; Billing ZIP <?= e($card['billing_zip']) ?></div>
          </div>
        </div>
        <form method="post" action="/billing/payment-method" style="margin-top:14px">
          <input type="hidden" name="action" value="remove">
          <button class="btn danger sm" type="submit">Remove card</button>
        </form>
      <?php else: ?>
        <?= empty_state('card', 'No card on file', 'Add a card to pay in one click.') ?>
      <?php endif; ?>
    </div>
  </div>
  <div class="card">
    <div class="card-head"><h2><?= $card ? 'Replace card' : 'Add a card' ?></h2></div>
    <div class="card-body">
      <form method="post" action="/billing/payment-method" autocomplete="off">
        <input type="hidden" name="return" value="<?= (int)$return ?>">
        <div class="field">
          <label for="card_number">Card number</label>
          <input type="text" id="card_number" name="card_number" inputmode="numeric" placeholder="0000 0000 0000 0000">
        </div>
        <div class="form-row">
          <div class="field">
            <label for="exp">Expiry (MM/YY)</label>
            <input type="text" id="exp" name="exp" placeholder="MM/YY" maxlength="5">
          </div>
          <div class="field">
            <label for="billing_zip">Billing ZIP</label>
            <input type="text" id="billing_zip" name="billing_zip" maxlength="10">
          </div>
        </div>
        <button class="btn" type="submit">Save card</button>
      </form>
    </div>
  </div>
</div>
