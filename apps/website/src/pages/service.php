<?php
$slug = isset($_GET['slug']) ? (string) $_GET['slug'] : '';
$service = find_by_slug(services_all(), $slug);
if (!$service) {
    return not_found();
}

$meta['title'] = $service['name'];
$meta['description'] = arr($service, 'summary', '');

$hq   = (array) arr($company, 'hq', array());
$faqs = array_slice((array) arr($profile, 'faq', array()), 0, 3);
$noun = customer_word();
$nouns = customer_word(true);

page_hero(
    $service['name'],
    arr($service, 'summary', ''),
    array(array('Services', '/services'), array($service['name'], null)),
    'Services'
);
?>

<section class="section">
  <div class="container with-sidebar">
    <div>
      <div class="service-intro">
        <span class="icon-badge icon-badge--lg"><?php echo icon($service['icon']); ?></span>
        <div class="prose">
          <h2>Overview</h2>
          <p class="lead"><?php echo e(arr($service, 'description', '')); ?></p>
        </div>
      </div>

      <hr>

      <h2 style="font-size:1.550rem">How it works</h2>
      <ol class="steps">
        <li>
          <div>
            <h3>Get in touch</h3>
            <p>Call us at <?php echo e(arr($hq, 'phone', '')); ?>, send a message through our <a href="/contact">contact form</a> or, if you are already a <?php echo e($noun); ?>, sign in to <?php echo e(portal_name()); ?>.</p>
          </div>
        </li>
        <li>
          <div>
            <h3>Meet the right people</h3>
            <p>We connect you with the <?php echo e($service['name']); ?> team at the location that suits you, and agree the next steps together.</p>
          </div>
        </li>
        <li>
          <div>
            <h3>Stay informed</h3>
            <p>Updates, documents and messages are available in <?php echo e(portal_name()); ?>, so you always know where things stand.</p>
          </div>
        </li>
      </ol>

      <?php if ($faqs) { ?>
      <hr>
      <h2 style="font-size:1.550rem">Common questions</h2>
      <div class="faq">
        <?php foreach ($faqs as $f) { ?>
        <details>
          <summary><?php echo e(arr($f, 'q', '')); ?> <?php echo icon('chevron-down'); ?></summary>
          <p><?php echo e(arr($f, 'a', '')); ?></p>
        </details>
        <?php } ?>
      </div>
      <p style="margin-top:18px"><a class="link-arrow" href="/faq">See all questions <?php echo icon('arrow-right', 'icon--sm'); ?></a></p>
      <?php } ?>
    </div>

    <aside>
      <div class="panel panel--dark">
        <h2>Talk to us about <?php echo e($service['name']); ?></h2>
        <ul class="contact-list">
          <li><?php echo icon('phone'); ?><span><strong>Phone</strong><a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo e(arr($hq, 'phone', '')); ?></a></span></li>
          <li><?php echo icon('mail'); ?><span><strong>Email</strong><a href="mailto:<?php echo e(arr($company, 'emails.info', '')); ?>"><?php echo e(arr($company, 'emails.info', '')); ?></a></span></li>
        </ul>
        <p style="margin-top:20px"><a class="btn btn--accent btn--block" href="/contact?topic=Services">Send an inquiry</a></p>
      </div>

      <div class="panel">
        <h2>All services</h2>
        <ul class="link-list">
          <?php foreach (services_all() as $s) { ?>
          <li><a href="<?php echo e($s['url']); ?>"<?php echo $s['slug'] === $service['slug'] ? ' aria-current="page"' : ''; ?>><?php echo e($s['name']); ?> <?php echo icon('arrow-right', 'icon--sm'); ?></a></li>
          <?php } ?>
        </ul>
      </div>

      <a class="download" href="/download.php?file=services-guide.pdf">
        <span class="download__icon"><?php echo icon('document'); ?></span>
        <span><strong>Services guide</strong><small>Download PDF</small></span>
        <?php echo icon('download'); ?>
      </a>
    </aside>
  </div>
</section>

<section class="portal-band">
  <div class="portal-band__bg" aria-hidden="true"><?php echo hero_pattern($theme['hero_pattern'], 'pb'); ?></div>
  <div class="container portal-band__inner">
    <div>
      <p class="eyebrow">Already one of our <?php echo e($nouns); ?>?</p>
      <h2><?php echo e(arr($profile, 'portal.tagline', 'Your account, online.')); ?></h2>
      <p><?php echo e(arr($profile, 'portal.login_blurb', '')); ?></p>
    </div>
    <div class="portal-band__actions">
      <a class="btn btn--accent btn--lg" href="<?php echo e(portal_url()); ?>">Sign in to <?php echo e(portal_name()); ?> <?php echo icon('arrow-right', 'icon--sm'); ?></a>
    </div>
  </div>
</section>
