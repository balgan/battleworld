<?php
/**
 * Site chrome: document head, header, navigation and footer.
 * Expects $content and $meta from the front controller.
 */

$site_name  = arr($company, 'name', 'Company');
$page_title = $meta['title'] !== ''
    ? $meta['title'] . ' | ' . $site_name
    : $site_name . ' | ' . arr($company, 'tagline', '');
$canonical  = abs_url(current_path());
$services   = services_all();
$hq         = (array) arr($company, 'hq', array());
$offices    = offices_all();
$path       = rtrim(current_path(), '/');
$section    = $path === '' ? 'home' : explode('/', ltrim($path, '/'))[0];
$asset_ver  = substr(md5((string) @filemtime(PUBLIC_DIR . '/assets/css/site.css')), 0, 8);

$org = array(
    '@context'    => 'https://schema.org',
    '@type'       => 'Organization',
    'name'        => $site_name,
    'legalName'   => arr($company, 'legal_name', $site_name),
    'url'         => abs_url('/'),
    'logo'        => abs_url('/logo.svg'),
    'description' => arr($company, 'description', ''),
    'foundingDate' => (string) arr($company, 'founded', ''),
    'email'       => arr($company, 'emails.info', ''),
    'telephone'   => arr($hq, 'phone', ''),
    'address'     => array(
        '@type'           => 'PostalAddress',
        'streetAddress'   => arr($hq, 'street', ''),
        'addressLocality' => arr($hq, 'city', ''),
        'addressRegion'   => arr($hq, 'state', ''),
        'postalCode'      => arr($hq, 'zip', ''),
        'addressCountry'  => 'US',
    ),
);

$nav_about = array(
    array('/about', 'Our story', 'Who we are and what we stand for'),
    array('/team', 'Leadership', 'The people who lead ' . $site_name),
    array('/locations', 'Locations', 'Find an office near you'),
    array('/news', 'Newsroom', 'Announcements and press releases'),
    array('/careers', 'Careers', 'Build your career with us'),
);
?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?php echo e($page_title); ?></title>
<meta name="description" content="<?php echo e($meta['description']); ?>">
<meta name="robots" content="<?php echo e($meta['robots']); ?>">
<link rel="canonical" href="<?php echo e($canonical); ?>">
<meta name="theme-color" content="<?php echo e($theme['primary']); ?>">
<meta property="og:type" content="website">
<meta property="og:site_name" content="<?php echo e($site_name); ?>">
<meta property="og:title" content="<?php echo e($meta['title'] !== '' ? $meta['title'] : $site_name); ?>">
<meta property="og:description" content="<?php echo e($meta['description']); ?>">
<meta property="og:url" content="<?php echo e($canonical); ?>">
<meta property="og:image" content="<?php echo e(abs_url('/logo.svg')); ?>">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="<?php echo e($meta['title'] !== '' ? $meta['title'] : $site_name); ?>">
<meta name="twitter:description" content="<?php echo e($meta['description']); ?>">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="sitemap" type="application/xml" href="/sitemap.xml">
<style><?php echo theme_css_vars($theme); ?></style>
<link rel="stylesheet" href="/assets/css/site.css?v=<?php echo $asset_ver; ?>">
<script type="application/ld+json"><?php echo json_encode($org); ?></script>
</head>
<body class="style-<?php echo e($theme['style']); ?> pattern-<?php echo e($theme['hero_pattern']); ?> section-<?php echo e(preg_replace('/[^a-z0-9-]/', '', strtolower($section))); ?> <?php echo e($meta['body_class']); ?>">
<a class="skip-link" href="#main">Skip to main content</a>

<div class="utility">
  <div class="container utility__inner">
    <div class="utility__contact">
      <a href="<?php echo e(tel_href(arr($hq, 'phone', ''))); ?>"><?php echo icon('phone'); ?><span><?php echo e(arr($hq, 'phone', '')); ?></span></a>
      <a href="/locations"><?php echo icon('pin'); ?><span><?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(arr($hq, 'state', '')); ?><?php if (count($offices) > 1) { ?><span class="utility__more"> and <?php echo count($offices) - 1; ?> more location<?php echo count($offices) > 2 ? 's' : ''; ?></span><?php } ?></span></a>
    </div>
    <nav class="utility__links" aria-label="Quick links">
      <a href="/careers">Careers</a>
      <a href="/news">Newsroom</a>
      <a href="/faq">Help</a>
      <a href="<?php echo e(portal_url()); ?>"><?php echo icon('lock'); ?><span><?php echo e(portal_name()); ?> sign in</span></a>
    </nav>
  </div>
</div>

<header class="site-header" id="top">
  <div class="container site-header__inner">
    <a href="/" class="site-header__brand" aria-label="<?php echo e($site_name); ?> home"><?php echo logo_html(); ?></a>

    <button class="nav-toggle" type="button" aria-controls="site-nav" aria-expanded="false" aria-label="Open menu">
      <?php echo icon('menu', 'nav-toggle__open'); ?><?php echo icon('close', 'nav-toggle__close'); ?>
    </button>

    <nav class="site-nav" id="site-nav" aria-label="Main">
      <ul class="site-nav__list">
        <li class="has-menu<?php echo $section === 'services' ? ' is-current' : ''; ?>">
          <a href="/services" aria-haspopup="true" aria-expanded="false">Services<?php echo icon('chevron-down', 'icon--sm'); ?></a>
          <div class="menu menu--wide">
            <div class="menu__grid">
              <?php foreach ($services as $s) { ?>
              <a class="menu__item" href="<?php echo e($s['url']); ?>">
                <span class="menu__icon"><?php echo icon($s['icon']); ?></span>
                <span><strong><?php echo e($s['name']); ?></strong><small><?php echo e($s['summary']); ?></small></span>
              </a>
              <?php } ?>
            </div>
            <a class="menu__all" href="/services">View all services <?php echo icon('arrow-right', 'icon--sm'); ?></a>
          </div>
        </li>
        <li class="has-menu<?php echo in_array($section, array('about', 'team', 'locations'), true) ? ' is-current' : ''; ?>">
          <a href="/about" aria-haspopup="true" aria-expanded="false">About<?php echo icon('chevron-down', 'icon--sm'); ?></a>
          <div class="menu">
            <?php foreach ($nav_about as $item) { ?>
            <a class="menu__item menu__item--plain" href="<?php echo $item[0]; ?>">
              <span><strong><?php echo e($item[1]); ?></strong><small><?php echo e($item[2]); ?></small></span>
            </a>
            <?php } ?>
          </div>
        </li>
        <li<?php echo $section === 'news' ? ' class="is-current"' : ''; ?>><a href="/news">News</a></li>
        <li<?php echo $section === 'careers' ? ' class="is-current"' : ''; ?>><a href="/careers">Careers</a></li>
        <li<?php echo $section === 'contact' ? ' class="is-current"' : ''; ?>><a href="/contact">Contact</a></li>
      </ul>
      <div class="site-nav__actions">
        <form class="nav-search" action="/search" method="get" role="search">
          <label class="sr-only" for="nav-q">Search this site</label>
          <input id="nav-q" type="search" name="q" placeholder="Search" autocomplete="off">
          <button type="submit" aria-label="Search"><?php echo icon('search'); ?></button>
        </form>
        <a class="btn btn--primary btn--sm" href="<?php echo e(portal_url()); ?>"><?php echo icon('lock', 'icon--sm'); ?><?php echo e(portal_name()); ?></a>
      </div>
    </nav>
  </div>
</header>

<main id="main">
<?php echo $content; ?>
</main>

<footer class="site-footer">
  <div class="container">
    <div class="site-footer__top">
      <div class="site-footer__brand">
        <a href="/" aria-label="<?php echo e($site_name); ?> home"><?php echo logo_html('logo--inverse'); ?></a>
        <p><?php echo e(arr($company, 'description', '')); ?></p>
        <?php $certs = (array) arr($company, 'certifications', array()); if ($certs) { ?>
        <ul class="badge-list">
          <?php foreach ($certs as $cert) { ?><li><?php echo icon('shield', 'icon--sm'); ?><?php echo e($cert); ?></li><?php } ?>
        </ul>
        <?php } ?>
      </div>

      <nav class="site-footer__col" aria-label="Services">
        <h2>Services</h2>
        <ul>
          <?php foreach ($services as $s) { ?><li><a href="<?php echo e($s['url']); ?>"><?php echo e($s['name']); ?></a></li><?php } ?>
        </ul>
      </nav>

      <nav class="site-footer__col" aria-label="Company">
        <h2>Company</h2>
        <ul>
          <li><a href="/about">About us</a></li>
          <li><a href="/team">Leadership</a></li>
          <li><a href="/news">Newsroom</a></li>
          <li><a href="/careers">Careers</a></li>
          <li><a href="/locations">Locations</a></li>
          <li><a href="/faq">Frequently asked questions</a></li>
          <li><a href="/contact">Contact us</a></li>
        </ul>
      </nav>

      <div class="site-footer__col site-footer__signup">
        <h2>Stay in touch</h2>
        <p>News and updates from <?php echo e($site_name); ?>, a few times a year.</p>
        <form class="signup" action="/newsletter" method="post">
          <label class="sr-only" for="signup-email">Email address</label>
          <input id="signup-email" type="email" name="email" placeholder="Email address" required>
          <button type="submit" class="btn btn--accent btn--sm">Subscribe</button>
        </form>
        <p class="site-footer__fine">You can unsubscribe at any time. See our <a href="/privacy">privacy policy</a>.</p>
      </div>
    </div>

    <div class="site-footer__offices">
      <?php foreach ($offices as $o) { ?>
      <address>
        <strong><?php echo e($o['is_hq'] ? arr($company, 'name', '') . ' Headquarters' : $o['name']); ?></strong>
        <?php if ($o['street'] !== '') { ?><span><?php echo e($o['street']); ?></span><?php } ?>
        <span><?php echo e(office_line($o)); ?></span>
        <?php if ($o['phone'] !== '') { ?><a href="<?php echo e(tel_href($o['phone'])); ?>"><?php echo e($o['phone']); ?></a><?php } ?>
      </address>
      <?php } ?>
    </div>

    <div class="site-footer__bottom">
      <p>&copy; <?php echo site_year(); ?> <?php echo e(rtrim(arr($company, 'legal_name', $site_name), '.')); ?>. All rights reserved.</p>
      <ul>
        <li><a href="/privacy">Privacy policy</a></li>
        <li><a href="/terms">Terms of use</a></li>
        <li><a href="/security">Security</a></li>
        <li><a href="/sitemap.xml">Sitemap</a></li>
        <li><a href="#top">Back to top</a></li>
      </ul>
    </div>
  </div>
</footer>

<div class="cookie-notice" id="cookie-notice" role="region" aria-label="Cookie notice" hidden>
  <div class="cookie-notice__text">
    <strong>We value your privacy</strong>
    <p>We use essential cookies to make this site work and optional analytics cookies to understand how it is used. See our <a href="/privacy#cookies">privacy policy</a>.</p>
  </div>
  <div class="cookie-notice__actions">
    <button type="button" class="btn btn--ghost btn--sm" data-cookie="essential">Essential only</button>
    <button type="button" class="btn btn--primary btn--sm" data-cookie="all">Accept all</button>
  </div>
</div>

<script src="/assets/js/site.js?v=<?php echo $asset_ver; ?>"></script>
</body>
</html>
