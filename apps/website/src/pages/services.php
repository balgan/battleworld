<?php
$meta['title'] = 'Services';
$meta['description'] = 'Explore the services offered by ' . $company['name'] . '.';

$services = services_all();
$hq = (array) arr($company, 'hq', array());

page_hero(
    'Our services',
    'Everything ' . $company['name'] . ' offers, in one place. Choose a service to learn more or get in touch and we will point you in the right direction.',
    array(array('Services', null)),
    'What we do'
);
?>

<section class="section">
  <div class="container">
    <div class="grid grid--2">
      <?php foreach ($services as $i => $s) { ?>
      <a class="card service-card service-card--wide" href="<?php echo e($s['url']); ?>" id="<?php echo e($s['slug']); ?>">
        <span class="icon-badge"><?php echo icon($s['icon']); ?></span>
        <span class="service-card__num"><?php echo sprintf('%02d', $i + 1); ?></span>
        <h2 style="font-size:1.500rem"><?php echo e($s['name']); ?></h2>
        <p><strong style="color:var(--ink)"><?php echo e($s['summary']); ?></strong></p>
        <p><?php echo e(excerpt(arr($s, 'description', ''), 190)); ?></p>
        <span class="link-arrow">Learn more <?php echo icon('arrow-right', 'icon--sm'); ?></span>
      </a>
      <?php } ?>
    </div>
  </div>
</section>

<section class="section section--alt">
  <div class="container split">
    <div>
      <p class="eyebrow">Not sure where to start?</p>
      <h2>Tell us what you need and we will take it from there.</h2>
      <p>Our team answers the phone Monday to Friday and replies to online inquiries within one business day. Existing <?php echo e(customer_word(true)); ?> can also reach us any time through <?php echo e(portal_name()); ?>.</p>
      <div class="hero__actions">
        <a class="btn btn--primary" href="/contact">Contact our team</a>
        <a class="btn btn--ghost" href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo icon('phone', 'icon--sm'); ?> <?php echo e(arr($hq, 'phone', '')); ?></a>
      </div>
    </div>
    <ul class="download-list">
      <li><a class="download" href="/download.php?file=services-guide.pdf">
        <span class="download__icon"><?php echo icon('document'); ?></span>
        <span><strong>Download the services guide</strong><small>PDF: all of our services in one document</small></span>
        <?php echo icon('download'); ?></a></li>
      <li><a class="download" href="<?php echo e(portal_url()); ?>">
        <span class="download__icon"><?php echo icon('lock'); ?></span>
        <span><strong><?php echo e(portal_name()); ?></strong><small><?php echo e(arr($profile, 'portal.tagline', 'Manage your account online')); ?></small></span>
        <?php echo icon('external'); ?></a></li>
      <li><a class="download" href="/faq">
        <span class="download__icon"><?php echo icon('info'); ?></span>
        <span><strong>Frequently asked questions</strong><small>Quick answers to the things we are asked most</small></span>
        <?php echo icon('arrow-right'); ?></a></li>
    </ul>
  </div>
</section>
