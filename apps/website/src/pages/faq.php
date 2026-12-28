<?php
$meta['title'] = 'Frequently asked questions';
$meta['description'] = 'Answers to the questions ' . $company['name'] . ' is asked most often.';

$faqs = (array) arr($profile, 'faq', array());
$hq = (array) arr($company, 'hq', array());

$general = array(
    array(
        'q' => 'How do I sign in to ' . portal_name() . '?',
        'a' => 'Choose ' . portal_name() . ' at the top of any page and sign in with your email address and password. If you have forgotten your password, use the reset link on the sign-in page or call us at ' . arr($hq, 'phone', 'our main number') . '.',
    ),
    array(
        'q' => 'What are your hours?',
        'a' => 'Our offices are open Monday to Friday. Hours for each location are listed on our locations page. ' . portal_name() . ' is available around the clock.',
    ),
    array(
        'q' => 'How do I update my contact details?',
        'a' => 'Sign in to ' . portal_name() . ' and choose Profile, or contact us and we will update your details once we have verified your identity.',
    ),
    array(
        'q' => 'How is my personal information protected?',
        'a' => 'We limit access to your information to the people who need it, encrypt data in transit and review our safeguards regularly. Our privacy policy explains what we collect and why.',
    ),
);

$ld = array('@context' => 'https://schema.org', '@type' => 'FAQPage', 'mainEntity' => array());
foreach (array_merge($faqs, $general) as $f) {
    $ld['mainEntity'][] = array(
        '@type' => 'Question',
        'name' => arr($f, 'q', ''),
        'acceptedAnswer' => array('@type' => 'Answer', 'text' => arr($f, 'a', '')),
    );
}

page_hero(
    'Frequently asked questions',
    'Quick answers to the things we are asked most. Can\'t find what you need? Our team is happy to help.',
    array(array('Help', null)),
    'Help center'
);
?>
<script type="application/ld+json"><?php echo json_encode($ld); ?></script>

<section class="section">
  <div class="container with-sidebar">
    <div>
      <?php if ($faqs) { ?>
      <h2 style="font-size:1.550rem">Popular questions</h2>
      <div class="faq" style="margin-bottom:48px">
        <?php foreach ($faqs as $i => $f) { ?>
        <details<?php echo $i === 0 ? ' open' : ''; ?>>
          <summary><?php echo e(arr($f, 'q', '')); ?> <?php echo icon('chevron-down'); ?></summary>
          <p><?php echo e(arr($f, 'a', '')); ?></p>
        </details>
        <?php } ?>
      </div>
      <?php } ?>

      <h2 style="font-size:1.550rem">Your account and this website</h2>
      <div class="faq">
        <?php foreach ($general as $f) { ?>
        <details>
          <summary><?php echo e($f['q']); ?> <?php echo icon('chevron-down'); ?></summary>
          <p><?php echo e($f['a']); ?></p>
        </details>
        <?php } ?>
      </div>
    </div>

    <aside>
      <div class="panel panel--dark">
        <h2>Still have a question?</h2>
        <p>Our team replies to online inquiries within one business day.</p>
        <ul class="contact-list">
          <li><?php echo icon('phone'); ?><span><strong>Phone</strong><a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo e(arr($hq, 'phone', '')); ?></a></span></li>
          <li><?php echo icon('mail'); ?><span><strong>Email</strong><a href="mailto:<?php echo e(arr($company, 'emails.support', '')); ?>"><?php echo e(arr($company, 'emails.support', '')); ?></a></span></li>
        </ul>
        <p style="margin-top:20px"><a class="btn btn--accent btn--block" href="/contact">Contact us</a></p>
      </div>
      <a class="download" href="<?php echo e(portal_url()); ?>">
        <span class="download__icon"><?php echo icon('lock'); ?></span>
        <span><strong><?php echo e(portal_name()); ?></strong><small><?php echo e(arr($profile, 'portal.tagline', '')); ?></small></span>
        <?php echo icon('external'); ?>
      </a>
    </aside>
  </div>
</section>
