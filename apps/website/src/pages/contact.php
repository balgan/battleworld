<?php
$meta['title'] = 'Contact us';
$meta['description'] = 'Get in touch with ' . $company['name'] . ' by phone, email or our online form.';

$topics = array('General inquiry', 'Services', 'Billing', 'Media', 'Careers', 'Website feedback');
$hq     = (array) arr($company, 'hq', array());
$emails = (array) arr($company, 'emails', array());

$name    = isset($_REQUEST['name']) ? trim($_REQUEST['name']) : '';
$email   = isset($_REQUEST['email']) ? trim($_REQUEST['email']) : '';
$phone   = isset($_REQUEST['phone']) ? trim($_REQUEST['phone']) : '';
$topic   = isset($_REQUEST['topic']) ? trim($_REQUEST['topic']) : $topics[0];
$message = isset($_REQUEST['message']) ? trim($_REQUEST['message']) : '';

$errors = array();
$sent   = false;

if (isset($_REQUEST['send'])) {
    if ($name === '') {
        $errors[] = 'Please tell us your name.';
    }
    if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
        $errors[] = 'Please enter a valid email address so we can reply.';
    }
    if (strlen($message) < 10) {
        $errors[] = 'Please add a little more detail to your message.';
    }

    if (!$errors) {
        csv_append('contact_submissions.csv', array(
            date('Y-m-d H:i:s'), $name, $email, $phone, $topic, $message, client_ip(),
            isset($_SERVER['HTTP_USER_AGENT']) ? $_SERVER['HTTP_USER_AGENT'] : '',
        ));
        notify_admin('Website inquiry: ' . $topic, "From: $name <$email>\nPhone: $phone\n\n$message");
        $sent = true;
    }
}

page_hero(
    'Contact us',
    'Questions, feedback or a request? Send us a message and the right team will reply within one business day.',
    array(array('Contact', null)),
    'Get in touch'
);
?>

<section class="section">
  <div class="container with-sidebar">
    <div>
      <?php if ($sent) { ?>
      <div class="confirmation" style="text-align:left;margin:0">
        <span class="confirmation__mark"><?php echo icon('check'); ?></span>
        <h2>Thank you, <?php echo $name; ?>.</h2>
        <p class="lead">Your message has been sent to our <?php echo e(strtolower($topic)); ?> team. We will reply to <?php echo e($email); ?> within one business day.</p>
        <p>If your inquiry is urgent, please call us at <a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo e(arr($hq, 'phone', '')); ?></a>.</p>
        <p><a class="btn btn--primary" href="/">Back to home</a> <a class="btn btn--ghost" href="/contact">Send another message</a></p>
      </div>
      <?php } else { ?>

      <?php if ($errors) { ?>
      <div class="alert alert--error" role="alert">
        <?php echo icon('info'); ?>
        <div>
          <p><strong>We could not send your message yet.</strong></p>
          <ul style="margin:.4em 0 0">
            <?php foreach ($errors as $error) { ?><li><?php echo e($error); ?></li><?php } ?>
          </ul>
        </div>
      </div>
      <?php } ?>

      <h2 style="font-size:1.550rem">Send us a message</h2>
      <form class="form" action="/contact" method="post">
        <div class="form__row">
          <div class="field">
            <label for="contact-name">Your name <span class="req">*</span></label>
            <input id="contact-name" type="text" name="name" value="<?php echo e($name); ?>" autocomplete="name" required>
          </div>
          <div class="field">
            <label for="contact-email">Email address <span class="req">*</span></label>
            <input id="contact-email" type="email" name="email" value="<?php echo e($email); ?>" autocomplete="email" required>
          </div>
        </div>
        <div class="form__row">
          <div class="field">
            <label for="contact-phone">Phone number</label>
            <input id="contact-phone" type="tel" name="phone" value="<?php echo e($phone); ?>" autocomplete="tel">
          </div>
          <div class="field">
            <label for="contact-topic">How can we help?</label>
            <select id="contact-topic" name="topic">
              <?php foreach ($topics as $t) { ?>
              <option<?php echo $t === $topic ? ' selected' : ''; ?>><?php echo e($t); ?></option>
              <?php } ?>
            </select>
          </div>
        </div>
        <div class="field">
          <label for="contact-message">Message <span class="req">*</span></label>
          <textarea id="contact-message" name="message" rows="7" required><?php echo e($message); ?></textarea>
          <span class="hint">Please do not include account numbers or other sensitive details. For account questions, use <?php echo e(portal_name()); ?>.</span>
        </div>
        <div class="form__actions">
          <button type="submit" name="send" value="1" class="btn btn--primary btn--lg">Send message</button>
          <p class="form__note">By sending this form you agree to our <a href="/privacy">privacy policy</a>.</p>
        </div>
      </form>
      <?php } ?>
    </div>

    <aside>
      <div class="panel panel--dark">
        <h2>Head office</h2>
        <ul class="contact-list">
          <li><?php echo icon('pin'); ?><span><strong>Address</strong><?php echo e(arr($hq, 'street', '')); ?><br><?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(arr($hq, 'state', '')); ?> <?php echo e(arr($hq, 'zip', '')); ?></span></li>
          <li><?php echo icon('phone'); ?><span><strong>Phone</strong><a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo e(arr($hq, 'phone', '')); ?></a></span></li>
          <li><?php echo icon('clock'); ?><span><strong>Hours</strong>Monday to Friday, 8:00 am to 5:30 pm</span></li>
        </ul>
        <p style="margin-top:20px"><a class="link-arrow" href="/locations">All locations <?php echo icon('arrow-right', 'icon--sm'); ?></a></p>
      </div>

      <div class="panel">
        <h2>Email the right team</h2>
        <ul class="contact-list">
          <?php
          $labels = array(
              'info' => 'General inquiries', 'support' => 'Support', 'billing' => 'Billing',
              'press' => 'Media', 'careers' => 'Careers', 'privacy' => 'Privacy',
          );
          foreach ($labels as $key => $label) {
              if (empty($emails[$key])) { continue; } ?>
          <li><?php echo icon('mail'); ?><span><strong><?php echo e($label); ?></strong><a href="mailto:<?php echo e($emails[$key]); ?>"><?php echo e($emails[$key]); ?></a></span></li>
          <?php } ?>
        </ul>
      </div>

      <a class="download" href="<?php echo e(portal_url()); ?>">
        <span class="download__icon"><?php echo icon('lock'); ?></span>
        <span><strong><?php echo e(portal_name()); ?></strong><small>Existing <?php echo e(customer_word(true)); ?>: sign in for account help</small></span>
        <?php echo icon('external'); ?>
      </a>
    </aside>
  </div>
</section>
