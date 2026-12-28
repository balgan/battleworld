<?php
$meta['title'] = 'Newsletter';
$meta['robots'] = 'noindex, follow';

$email = isset($_POST['email']) ? trim($_POST['email']) : '';
$ok = false;
$error = '';

if (is_post()) {
    if (filter_var($email, FILTER_VALIDATE_EMAIL)) {
        $source = isset($_POST['source']) ? substr((string) $_POST['source'], 0, 20) : 'footer';
        csv_append('newsletter.csv', array(date('Y-m-d H:i:s'), $email, $source, client_ip()));
        $ok = true;
    } else {
        $error = 'Please enter a valid email address.';
    }
}

page_hero(
    $ok ? 'You are subscribed' : 'Stay in touch',
    $ok ? '' : 'News and updates from ' . $company['name'] . ', a few times a year. No spam, and you can unsubscribe at any time.',
    array(array('Newsletter', null)),
    'Newsletter'
);
?>

<section class="section">
  <div class="container container--narrow">
    <?php if ($ok) { ?>
    <div class="confirmation">
      <span class="confirmation__mark"><?php echo icon('check'); ?></span>
      <h2>Thank you for subscribing</h2>
      <p class="lead">We have added <strong><?php echo e($email); ?></strong> to our mailing list. Look out for our next update.</p>
      <p><a class="btn btn--primary" href="/news">Read the latest news</a></p>
    </div>
    <?php } else { ?>
    <?php if ($error !== '') { ?>
    <div class="alert alert--error" role="alert"><?php echo icon('info'); ?><p><?php echo e($error); ?></p></div>
    <?php } ?>
    <form class="form panel" action="/newsletter" method="post">
      <input type="hidden" name="source" value="page">
      <div class="field">
        <label for="nl-email">Email address</label>
        <input id="nl-email" type="email" name="email" value="<?php echo e($email); ?>" required>
        <span class="hint">We only use your address to send our newsletter. See our <a href="/privacy">privacy policy</a>.</span>
      </div>
      <div class="form__actions">
        <button type="submit" class="btn btn--primary">Subscribe</button>
      </div>
    </form>
    <?php } ?>
  </div>
</section>
