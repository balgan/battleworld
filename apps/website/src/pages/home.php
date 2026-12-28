<?php
$meta['body_class'] = 'page-home';

$services     = services_all();
$news         = array_slice(news_all(), 0, 3);
$stats        = (array) arr($company, 'stats', array());
$testimonials = (array) arr($profile, 'testimonials', array());
$about        = (array) arr($company, 'about_long', array());
$certs        = (array) arr($company, 'certifications', array());
$partners     = (array) arr($company, 'partners', array());
$values       = (array) arr($company, 'values', array());
$announcement = announcement_get();
$hq           = (array) arr($company, 'hq', array());
?>

<?php if ($announcement !== '') { ?>
<div class="announce" role="status">
  <div class="container announce__inner">
    <span class="announce__icon"><?php echo icon('megaphone'); ?></span>
    <div class="announce__text"><?php echo $announcement; ?></div>
  </div>
</div>
<?php } ?>

<section class="hero">
  <div class="hero__bg" aria-hidden="true"><?php echo hero_pattern($theme['hero_pattern']); ?></div>
  <div class="container hero__inner">
    <div class="hero__copy">
      <?php
        // What a company says about itself above its tagline: where it is from and since when.
        $hq = arr($company, 'hq', array());
        $eyebrow = trim(arr($hq, 'city', '') . (arr($hq, 'state', '') !== '' ? ', ' . arr($hq, 'state', '') : ''));
        if (arr($company, 'founded', '') !== '') {
            $eyebrow = ($eyebrow !== '' ? $eyebrow . ' · ' : '') . 'Since ' . arr($company, 'founded', '');
        }
        if ($eyebrow === '') { $eyebrow = arr($site, 'meta.industry_name', ''); }
      ?>
      <p class="eyebrow"><?php echo e($eyebrow); ?></p>
      <h1><?php echo e(arr($company, 'tagline', $company['name'])); ?></h1>
      <p class="lead"><?php echo e(arr($company, 'description', '')); ?></p>
      <div class="hero__actions">
        <a class="btn btn--accent btn--lg" href="/services">Explore our services <?php echo icon('arrow-right', 'icon--sm'); ?></a>
        <a class="btn btn--outline btn--lg" href="/contact">Talk to our team</a>
      </div>
      <?php if ($certs) { ?>
      <ul class="hero__trust">
        <?php foreach (array_slice($certs, 0, 3) as $cert) { ?>
        <li><?php echo icon('check', 'icon--sm'); ?><?php echo e($cert); ?></li>
        <?php } ?>
      </ul>
      <?php } ?>
    </div>

    <aside class="hero__panel" aria-label="<?php echo e(portal_name()); ?>">
      <div class="portal-card">
        <div class="portal-card__head">
          <span class="icon-badge"><?php echo icon('lock'); ?></span>
          <div>
            <p class="portal-card__name"><?php echo e(portal_name()); ?></p>
            <p class="portal-card__tag"><?php echo e(arr($profile, 'portal.tagline', '')); ?></p>
          </div>
        </div>
        <p class="portal-card__blurb"><?php echo e(arr($profile, 'portal.login_blurb', 'Sign in to manage your account online.')); ?></p>
        <a class="btn btn--primary btn--block" href="<?php echo e(portal_url()); ?>">Sign in <?php echo icon('arrow-right', 'icon--sm'); ?></a>
        <p class="portal-card__help">Need help signing in? Call <a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo e(arr($hq, 'phone', '')); ?></a></p>
      </div>
    </aside>
  </div>
</section>

<?php if ($stats) { ?>
<section class="stats-band" aria-label="<?php echo e($company['name']); ?> at a glance">
  <div class="container">
    <dl class="stats">
      <?php foreach ($stats as $stat) { ?>
      <div class="stat">
        <dt><?php echo e(arr($stat, 'label', '')); ?></dt>
        <dd><?php echo e(arr($stat, 'value', '')); ?></dd>
      </div>
      <?php } ?>
    </dl>
  </div>
</section>
<?php } ?>

<section class="section section--services">
  <div class="container">
    <?php section_head('What we do', 'Services built around our ' . customer_word(true), 'Explore how ' . $company['name'] . ' can help.'); ?>
    <div class="grid grid--3 service-grid">
      <?php foreach ($services as $i => $s) { ?>
      <a class="card service-card" href="<?php echo e($s['url']); ?>">
        <span class="icon-badge"><?php echo icon($s['icon']); ?></span>
        <span class="service-card__num"><?php echo sprintf('%02d', $i + 1); ?></span>
        <h3><?php echo e($s['name']); ?></h3>
        <p><?php echo e($s['summary']); ?></p>
        <span class="link-arrow">Learn more <?php echo icon('arrow-right', 'icon--sm'); ?></span>
      </a>
      <?php } ?>
    </div>
  </div>
</section>

<section class="section section--alt section--about">
  <div class="container split">
    <div class="split__copy">
      <p class="eyebrow">About <?php echo e($company['name']); ?></p>
      <h2><?php echo e(arr($company, 'mission', '')); ?></h2>
      <?php if (!empty($about[0])) { ?><p><?php echo e($about[0]); ?></p><?php } ?>
      <a class="btn btn--primary" href="/about">Our story <?php echo icon('arrow-right', 'icon--sm'); ?></a>
    </div>
    <ul class="value-list">
      <?php foreach ($values as $value) { ?>
      <li>
        <span class="value-list__mark"><?php echo icon('check'); ?></span>
        <div>
          <h3><?php echo e(arr($value, 'title', '')); ?></h3>
          <p><?php echo e(arr($value, 'text', '')); ?></p>
        </div>
      </li>
      <?php } ?>
    </ul>
  </div>
</section>

<?php if ($testimonials) { ?>
<section class="section section--testimonials">
  <div class="container">
    <?php section_head('In their words', 'What our ' . customer_word(true) . ' say'); ?>
    <div class="grid grid--3">
      <?php foreach ($testimonials as $t) { ?>
      <figure class="card quote-card">
        <svg class="quote-card__mark" viewBox="0 0 40 30" width="40" height="30" aria-hidden="true"><path fill="currentColor" d="M0 30V17.500C0 7.500 5 1.500 15 0l1.500 4.500C11 6 8.500 9.500 8.500 14H16v16zm23 0V17.500C23 7.500 28 1.500 38 0l1.500 4.500C34 6 31.500 9.500 31.500 14H39v16z"/></svg>
        <blockquote><p><?php echo e(arr($t, 'quote', '')); ?></p></blockquote>
        <figcaption>
          <?php echo avatar(arr($t, 'name', '')); ?>
          <span><strong><?php echo e(arr($t, 'name', '')); ?></strong><small><?php echo e(arr($t, 'role', '')); ?></small></span>
        </figcaption>
      </figure>
      <?php } ?>
    </div>
  </div>
</section>
<?php } ?>

<section class="portal-band">
  <div class="portal-band__bg" aria-hidden="true"><?php echo hero_pattern($theme['hero_pattern'], 'pb'); ?></div>
  <div class="container portal-band__inner">
    <div>
      <p class="eyebrow"><?php echo e(portal_name()); ?></p>
      <h2><?php echo e(arr($profile, 'portal.tagline', 'Your account, online.')); ?></h2>
      <p><?php echo e(arr($profile, 'portal.login_blurb', '')); ?></p>
    </div>
    <div class="portal-band__actions">
      <a class="btn btn--accent btn--lg" href="<?php echo e(portal_url()); ?>">Sign in to <?php echo e(portal_name()); ?> <?php echo icon('arrow-right', 'icon--sm'); ?></a>
      <a class="btn btn--outline-light btn--lg" href="/faq">Get help</a>
    </div>
  </div>
</section>

<?php if ($news) { ?>
<section class="section section--news">
  <div class="container">
    <div class="section-head section-head--row">
      <div>
        <p class="eyebrow">Newsroom</p>
        <h2>Latest from <?php echo e($company['name']); ?></h2>
      </div>
      <a class="link-arrow" href="/news">All news <?php echo icon('arrow-right', 'icon--sm'); ?></a>
    </div>
    <div class="grid grid--3">
      <?php foreach ($news as $n) { ?>
      <article class="card news-card">
        <p class="news-card__meta"><?php echo icon('calendar', 'icon--sm'); ?><time datetime="<?php echo e($n['date']); ?>"><?php echo e(fmt_date($n['date'])); ?></time></p>
        <h3><a href="<?php echo e($n['url']); ?>"><?php echo e($n['title']); ?></a></h3>
        <p><?php echo e(arr($n, 'summary', '')); ?></p>
        <a class="link-arrow" href="<?php echo e($n['url']); ?>" aria-label="Read more: <?php echo e($n['title']); ?>">Read more <?php echo icon('arrow-right', 'icon--sm'); ?></a>
      </article>
      <?php } ?>
    </div>
  </div>
</section>
<?php } ?>

<?php if ($partners) { ?>
<section class="partners" aria-label="Partners and affiliations">
  <div class="container">
    <p class="partners__label">Proud to work with</p>
    <ul class="partners__list">
      <?php foreach ($partners as $p) { ?><li><?php echo e($p); ?></li><?php } ?>
    </ul>
  </div>
</section>
<?php } ?>

<section class="section section--cta">
  <div class="container">
    <div class="cta">
      <div>
        <h2>Have a question? We are here to help.</h2>
        <p>Reach our team at <a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo e(arr($hq, 'phone', '')); ?></a> or send us a message and we will get back to you within one business day.</p>
      </div>
      <div class="cta__actions">
        <a class="btn btn--primary btn--lg" href="/contact">Contact us</a>
        <a class="btn btn--ghost btn--lg" href="/locations">Find a location</a>
      </div>
    </div>
  </div>
</section>
